import os
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .core.config import get_settings
from .core.exceptions import AutoGraderException
from .api.router import api_router


def create_app() -> FastAPI:
    settings = get_settings()

    app = FastAPI(
        title="Unified Docker Auto-Grader & Submission Evaluator",
        description="Enterprise-grade 2-stage automated grading and metadata discovery platform for Docker container submissions.",
        version="1.0.0"
    )

    # CORS configuration
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # API Routes
    app.include_router(api_router)

    @app.get("/api/health", tags=["Health"])
    async def health_check():
        return {
            "status": "healthy",
            "timezone": settings.DISPLAY_TZ,
            "max_students": settings.MAX_STUDENTS,
            "docker_concurrency": settings.DOCKER_CONCURRENCY
        }

    # Exception Handlers
    @app.exception_handler(AutoGraderException)
    async def handle_autograder_exception(request: Request, exc: AutoGraderException):
        return JSONResponse(
            status_code=400,
            content={"detail": str(exc), "type": exc.__class__.__name__}
        )

    # Static assets and SPA mounting
    static_dir = os.path.join(os.path.dirname(__file__), "static")
    if os.path.isdir(static_dir):
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="static")

    return app


app = create_app()
