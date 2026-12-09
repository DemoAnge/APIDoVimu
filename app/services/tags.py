from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from app.models.schemas import TrackMetadata
from app.services.cover import best_thumbnail_url, cover_mime, resolve_cover, thumbnail_candidates, to_jpeg
from app.services.lyrics import lyrics_from_info_fields

_INVALID_FILENAME = set('\\/:*?"<>|\n\r')

__all__ = [
    "TagPayload",
    "best_thumbnail_url",
    "collect_tags",
    "embed_tags",
    "humanize_text",
    "pretty_filename",
    "resolve_cover",
    "thumbnail_candidates",
]


@dataclass
class TagPayload:
    title: str | None = None
    artist: str | None = None
    album: str | None = None
    album_artist: str | None = None
    track: int | None = None
    genre: str | None = None
    year: str | None = None
    lyrics: str | None = None
    comment: str | None = None
    thumbnail_url: str | None = None
    duration_seconds: int | None = None
    width: int | None = None
    height: int | None = None

    def to_schema(self, embedded: bool = False) -> TrackMetadata:
        """Map collected tags to the API metadata contract."""
        return TrackMetadata(
            title=self.title,
            artist=self.artist,
            album=self.album,
            album_artist=self.album_artist,
            track=self.track,
            genre=self.genre,
            year=self.year,
            lyrics=self.lyrics,
            comment=self.comment,
            thumbnail=self.thumbnail_url,
            duration_seconds=self.duration_seconds,
            width=self.width,
            height=self.height,
            embedded=embedded,
        )


def _text(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, (list, tuple)):
        parts = []
        for item in value:
            if isinstance(item, dict):
                name = item.get("name") or item.get("text")
                if name:
                    parts.append(str(name))
            elif item:
                parts.append(str(item))
        text = ", ".join(parts).strip()
        return text or None
    text = str(value).strip()
    return text or None


def humanize_text(value: str | None) -> str | None:
    """Turn yt-dlp restrictfilenames text into normal spaces."""
    if not value:
        return value
    text = value.strip()
    if "_-_" in text or (text.count("_") >= 2 and " " not in text):
        text = text.replace("_", " ")
    return " ".join(text.split()) or None


def _year(info: dict) -> str | None:
    for key in ("release_year", "release_date", "upload_date"):
        raw = info.get(key)
        if not raw:
            continue
        text = str(raw)
        if len(text) >= 4 and text[:4].isdigit():
            return text[:4]
    return None


def _parse_artist_title(title: str, artist: str | None) -> tuple[str | None, str]:
    if artist:
        return artist, title
    for sep in (" - ", " – ", " — "):
        if sep in title:
            left, right = title.split(sep, 1)
            if 1 < len(left.strip()) < 80 and right.strip():
                return left.strip(), right.strip()
    return artist, title


def collect_tags(info: dict) -> TagPayload:
    """Build a tag payload from yt-dlp info, splitting artist/title when needed."""
    raw_title = humanize_text(_text(info.get("track") or info.get("title"))) or "Sin título"
    artist = humanize_text(
        _text(info.get("artist"))
        or _text(info.get("artists"))
        or _text(info.get("creator"))
    )
    if artist:
        title = raw_title
        if artist.lower() == title.lower():
            artist, title = _parse_artist_title(raw_title, None)
    else:
        artist, title = _parse_artist_title(raw_title, None)
    if not artist:
        artist = humanize_text(_text(info.get("uploader")) or _text(info.get("channel")))
    album = humanize_text(_text(info.get("album")))
    if not album:
        playlist = humanize_text(_text(info.get("playlist_title") or info.get("playlist")))
        try:
            count = int(info.get("playlist_count") or 0)
        except (TypeError, ValueError):
            count = 0
        if playlist and count > 1:
            album = playlist
    lyrics = lyrics_from_info_fields(info)
    description = _text(info.get("description"))
    webpage = _text(info.get("webpage_url") or info.get("original_url"))
    comment_parts = [p for p in (webpage, description) if p]
    comment = "\n\n".join(comment_parts)[:4000] if comment_parts else None
    track = info.get("track_number") or info.get("playlist_index")
    try:
        track_n = int(track) if track is not None else None
    except (TypeError, ValueError):
        track_n = None
    duration = info.get("duration")
    try:
        duration_s = int(duration) if duration is not None else None
    except (TypeError, ValueError):
        duration_s = None
    width = info.get("width")
    height = info.get("height")
    try:
        width_i = int(width) if width else None
        height_i = int(height) if height else None
    except (TypeError, ValueError):
        width_i, height_i = None, None
    return TagPayload(
        title=title,
        artist=artist,
        album=album,
        album_artist=humanize_text(_text(info.get("album_artist"))) or artist,
        track=track_n,
        genre=_text(info.get("genre") or info.get("genres")),
        year=_year(info),
        lyrics=lyrics,
        comment=comment,
        thumbnail_url=best_thumbnail_url(info),
        duration_seconds=duration_s,
        width=width_i,
        height=height_i,
    )


def pretty_filename(tags: TagPayload, suffix: str) -> str:
    """Build a filesystem-safe 'Artist - Title.ext' name."""
    title = tags.title or "Sin título"
    artist = tags.artist
    if artist and artist.lower() not in title.lower():
        stem = f"{artist} - {title}"
    else:
        stem = title
    cleaned = "".join(" " if ch in _INVALID_FILENAME else ch for ch in stem)
    cleaned = " ".join(cleaned.split())[:120] or "dovimu"
    ext = suffix if suffix.startswith(".") else f".{suffix}"
    return cleaned + ext.lower()


def embed_tags(path: Path, tags: TagPayload, cover: bytes | None) -> bool:
    """Write title, artist, lyrics and cover into the media file when the format allows it."""
    suffix = path.suffix.lower()
    jpeg = to_jpeg(cover, path.parent) if cover else None
    if suffix in {".mp3", ".mp2"}:
        return _embed_mp3(path, tags, jpeg)
    if suffix in {".m4a", ".mp4", ".aac", ".m4b"}:
        return _embed_mp4(path, tags, jpeg)
    if suffix in {".ogg", ".opus", ".flac"}:
        return _embed_vorbis(path, tags, jpeg)
    return False


def _embed_mp3(path: Path, tags: TagPayload, cover: bytes | None) -> bool:
    from mutagen.id3 import (
        APIC,
        COMM,
        ID3,
        TALB,
        TCON,
        TIT2,
        TPE1,
        TPE2,
        TRCK,
        TYER,
        TXXX,
        USLT,
        WOAR,
        Encoding,
        ID3NoHeaderError,
    )
    from mutagen.mp3 import HeaderNotFoundError, MP3

    try:
        audio = MP3(path)
    except HeaderNotFoundError:
        header = ID3()
        header.save(path)
        audio = MP3(path)
    if audio.tags is None:
        try:
            audio.add_tags()
        except Exception:
            try:
                ID3(path)
            except ID3NoHeaderError:
                tags_header = ID3()
                tags_header.save(path)
            audio = MP3(path)
    id3 = audio.tags
    if id3 is None:
        raise RuntimeError("no se pudo crear el encabezado ID3")
    if tags.title:
        id3["TIT2"] = TIT2(encoding=Encoding.UTF8, text=tags.title)
    if tags.artist:
        id3["TPE1"] = TPE1(encoding=Encoding.UTF8, text=tags.artist)
    if tags.album:
        id3["TALB"] = TALB(encoding=Encoding.UTF8, text=tags.album)
    if tags.album_artist:
        id3["TPE2"] = TPE2(encoding=Encoding.UTF8, text=tags.album_artist)
    if tags.year:
        id3["TYER"] = TYER(encoding=Encoding.UTF8, text=tags.year)
    if tags.genre:
        id3["TCON"] = TCON(encoding=Encoding.UTF8, text=tags.genre)
    if tags.track:
        id3["TRCK"] = TRCK(encoding=Encoding.UTF8, text=str(tags.track))
    if tags.comment:
        id3["COMM"] = COMM(encoding=Encoding.UTF8, lang="eng", desc="", text=tags.comment)
    if tags.lyrics:
        id3.delall("USLT")
        id3.add(USLT(encoding=Encoding.UTF16, lang="und", desc="", text=tags.lyrics))
        id3.add(TXXX(encoding=Encoding.UTF16, desc="LYRICS", text=[tags.lyrics]))
    if tags.comment and tags.comment.startswith("http"):
        id3["WOAR"] = WOAR(url=tags.comment.split("\n", 1)[0])
    if cover:
        id3.delall("APIC")
        id3.add(
            APIC(
                encoding=Encoding.LATIN1,
                mime=cover_mime(cover),
                type=3,
                desc="Cover",
                data=cover,
            )
        )
    audio.save(v1=2, v2_version=3)
    return True


def _embed_mp4(path: Path, tags: TagPayload, cover: bytes | None) -> bool:
    from mutagen.mp4 import MP4, MP4Cover

    audio = MP4(path)
    if tags.title:
        audio["\xa9nam"] = [tags.title]
    if tags.artist:
        audio["\xa9ART"] = [tags.artist]
    if tags.album:
        audio["\xa9alb"] = [tags.album]
    if tags.album_artist:
        audio["aART"] = [tags.album_artist]
    if tags.year:
        audio["\xa9day"] = [tags.year]
    if tags.genre:
        audio["\xa9gen"] = [tags.genre]
    if tags.comment:
        audio["\xa9cmt"] = [tags.comment]
    if tags.lyrics:
        audio["\xa9lyr"] = [tags.lyrics]
    if tags.track:
        audio["trkn"] = [(tags.track, 0)]
    if cover:
        fmt = MP4Cover.FORMAT_PNG if cover_mime(cover) == "image/png" else MP4Cover.FORMAT_JPEG
        audio["covr"] = [MP4Cover(cover, imageformat=fmt)]
    audio.save()
    return True


def _embed_vorbis(path: Path, tags: TagPayload, cover: bytes | None) -> bool:
    import base64

    from mutagen import File as MutagenFile
    from mutagen.flac import Picture

    audio = MutagenFile(path)
    if audio is None:
        return False
    mapping = {
        "title": tags.title,
        "artist": tags.artist,
        "album": tags.album,
        "albumartist": tags.album_artist,
        "date": tags.year,
        "genre": tags.genre,
        "lyrics": tags.lyrics,
        "comment": tags.comment,
    }
    for key, value in mapping.items():
        if value:
            audio[key] = value
    if tags.track:
        audio["tracknumber"] = str(tags.track)
    if cover:
        picture = Picture()
        picture.type = 3
        picture.mime = cover_mime(cover)
        picture.desc = "Cover"
        picture.data = cover
        audio["metadata_block_picture"] = [base64.b64encode(picture.write()).decode("ascii")]
    audio.save()
    return True
