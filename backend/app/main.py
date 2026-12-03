"""LiveryTrace — 拍摄飞机助手 backend entry point."""
from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__, auth, config, db
from .api import adsb, airports, board, livery, logs, painted, runways, settings
from .api import auth as auth_api

app = FastAPI(title="LiveryTrace", version=__version__, docs_url="/api/docs",
              openapi_url="/api/openapi.json")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
    allow_credentials=True,
)

# Everything under /api needs a session except the handful of endpoints the
# login screen itself has to call. Static frontend files stay public so the SPA
# can boot and show the login form.
PUBLIC_PATHS = {
    "/api/health", "/api/auth/login", "/api/auth/me",
    "/api/openapi.json", "/api/docs",
}

# A read-only account may still manage its own session.
VIEWER_BLOCKED_PREFIXES = ("/api/logs",)
VIEWER_WRITE_PATHS = {
    "/api/auth/login", "/api/auth/logout", "/api/auth/credentials",
}
WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


@app.middleware("http")
async def auth_guard(request: Request, call_next):
    if request.method == "OPTIONS" or not auth.enabled():
        return await call_next(request)
    path = request.url.path
    if not path.startswith("/api/") or path in PUBLIC_PATHS:
        return await call_next(request)
    user = auth.current_user(request)
    if not user:
        return JSONResponse(
            {"detail": "未登录或登录已过期", "auth_required": True},
            status_code=401,
        )
    if not auth.is_admin(user) and path.startswith(VIEWER_BLOCKED_PREFIXES):
        return JSONResponse(
            {"detail": "只读账号无权访问该接口", "read_only": True},
            status_code=403,
        )
    if (request.method in WRITE_METHODS and not auth.is_admin(user)
            and path not in VIEWER_WRITE_PATHS):
        return JSONResponse(
            {
                "detail": f"当前账号（{user['username']}）是只读权限，不能修改数据",
                "read_only": True,
                "role": user.get("role") or "viewer",
            },
            status_code=403,
        )
    return await call_next(request)


for module in (airports, board, livery, settings, logs, runways,
               painted, adsb, auth_api):
    app.include_router(module.router, prefix="/api")

config.ensure_dirs()
auth.ensure_default_user()
app.mount("/api/photo/file", StaticFiles(directory=config.PHOTO_DIR), name="photos")


@app.get("/api/health")
async def health():
    cfg = config.load()
    return {
        "ok": True,
        "version": __version__,
        "data_dir": str(config.DATA_DIR),
        "paths": config.paths(),
        "providers": {pid: bool(p.get("enabled")) for pid, p in cfg["providers"].items()},
        "liveries": len(db.liveries_all()),
        "map_preset": cfg["map"]["preset"],
        "auth_required": auth.enabled(),
    }


def _static_dir() -> Path | None:
    candidates = [
        Path(os.environ["LT_STATIC_DIR"]) if os.environ.get("LT_STATIC_DIR") else None,
        config.BACKEND_DIR / "static",
        config.BACKEND_DIR.parent / "frontend" / "dist",
    ]
    for path in candidates:
        if path and (path / "index.html").exists():
            return path
    return None


STATIC = _static_dir()
if STATIC is not None:
    app.mount("/assets", StaticFiles(directory=STATIC / "assets"), name="assets")

    @app.get("/{full_path:path}")
    async def spa(full_path: str):
        if full_path.startswith("api/"):
            return JSONResponse({"detail": "not found"}, status_code=404)
        candidate = STATIC / full_path
        if full_path and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(STATIC / "index.html")
else:
    @app.get("/")
    async def placeholder():
        return {"detail": "前端尚未构建，运行 npm run build 或使用 docker 镜像"}
