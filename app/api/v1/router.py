from fastapi import APIRouter

from app.api.v1.endpoints import analyze, auth, consent, health, library

api_router = APIRouter()
api_router.include_router(health.router, tags=["health"])
api_router.include_router(auth.router, tags=["auth"])
api_router.include_router(analyze.router, tags=["analysis"])
api_router.include_router(consent.router, tags=["consent"])
api_router.include_router(library.router, tags=["library"])
