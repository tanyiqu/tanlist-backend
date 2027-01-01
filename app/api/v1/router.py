"""v1 路由聚合。"""
from fastapi import APIRouter

from app.api.v1 import auth, lists, overview, tags, tasks, users

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(lists.router)
api_router.include_router(tags.router)
api_router.include_router(tasks.router)
api_router.include_router(overview.router)
