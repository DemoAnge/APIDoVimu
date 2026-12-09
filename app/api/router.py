from fastapi import FastAPI

from app.api.routes import health, jobs, media, search


def register_routes(app: FastAPI) -> None:
    """Attach HTTP routes to the application."""
    app.include_router(health.router)
    app.include_router(media.router)
    app.include_router(jobs.router)
    app.include_router(search.router)
