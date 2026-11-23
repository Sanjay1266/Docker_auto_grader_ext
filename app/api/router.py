from fastapi import APIRouter
from .endpoints.roster import router as roster_router
from .endpoints.evaluate import router as evaluate_router
from .endpoints.jobs import router as jobs_router
from .endpoints.reports import router as reports_router

api_router = APIRouter(prefix="/api")
api_router.include_router(roster_router)
api_router.include_router(evaluate_router)
api_router.include_router(jobs_router)
api_router.include_router(reports_router)

__all__ = ["api_router"]
