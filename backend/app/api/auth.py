"""Login / logout, credential management and the user list (admin only)."""
from __future__ import annotations

import time

from fastapi import APIRouter, HTTPException, Request, Response

from .. import auth, db

router = APIRouter(tags=["auth"])


def _cookie(response: Response, token: str) -> None:
    response.set_cookie(
        auth.COOKIE_NAME,
        token,
        max_age=auth.session_seconds(),
        httponly=True,
        samesite="lax",
        path="/",
    )


def _actor(request: Request) -> dict:
    user = auth.current_user(request)
    if not user:
        raise HTTPException(401, "未登录")
    return user


def _admin(request: Request) -> dict:
    user = _actor(request)
    if not auth.is_admin(user):
        raise HTTPException(403, "只有管理员可以管理账号")
    return user


@router.get("/auth/me")
async def me(request: Request):
    return {"user": auth.public_user(request), "auth_required": auth.enabled()}


@router.post("/auth/login")
async def login(request: Request, response: Response, body: dict):
    try:
        token = auth.login(body.get("username", ""), body.get("password", ""), request)
    except auth.AuthError as exc:
        raise HTTPException(exc.status, str(exc)) from None
    _cookie(response, token)
    username = (body.get("username") or "").strip()
    return {"ok": True, "user": {
        "username": username,
        "role": db.user_role(username) or "viewer",
        "default_password": auth.is_default_password(username),
        "auth_disabled": False,
    }}


@router.post("/auth/logout")
async def logout(response: Response):
    response.delete_cookie(auth.COOKIE_NAME, path="/")
    return {"ok": True}


@router.post("/auth/credentials")
async def change_credentials(request: Request, response: Response, body: dict):
    """Change *your own* username / password."""
    if not auth.enabled():
        raise HTTPException(400, "鉴权已通过环境变量 LT_AUTH=off 关闭，无需修改账号")
    actor = _actor(request)
    try:
        token, username = auth.change_credentials(
            body.get("current_password", ""),
            body.get("username", ""),
            body.get("new_password", ""),
            actor=actor["username"],
        )
    except auth.AuthError as exc:
        raise HTTPException(exc.status, str(exc)) from None
    _cookie(response, token)
    return {"ok": True, "user": {
        "username": username,
        "role": db.user_role(username) or actor.get("role") or "viewer",
        "default_password": False,
        "auth_disabled": False,
    }}


# ------------------------------------------------------------------ users
@router.get("/auth/users")
async def list_users(request: Request):
    if not auth.enabled():
        return {"users": [], "auth_disabled": True,
                "note": "LT_AUTH=off，未启用账号体系"}
    _admin(request)
    users = db.user_list()
    for user in users:
        user["default_password"] = auth.is_default_password(user["username"])
    return {"users": users, "auth_disabled": False}


@router.post("/auth/users")
async def create_user(request: Request, body: dict):
    _admin(request)
    try:
        user = auth.create_user(
            body.get("username", ""),
            body.get("password", ""),
            (body.get("role") or "viewer").lower(),
        )
    except auth.AuthError as exc:
        raise HTTPException(exc.status, str(exc)) from None
    return {"ok": True, "user": {**user, "created_at": time.time()}}


@router.patch("/auth/users/{username}")
async def update_user(request: Request, username: str, body: dict):
    actor = _admin(request)
    target = db.user_get(username)
    if not target:
        raise HTTPException(404, f"用户 {username} 不存在")
    role = (body.get("role") or "").lower() or None
    password = body.get("password") or None
    if role and role not in ("admin", "viewer"):
        raise HTTPException(400, "角色只能是 admin 或 viewer")
    if role and target["username"] == actor["username"] and role != "admin":
        raise HTTPException(400, "不能把自己降权，请用另一个管理员账号操作")
    if role and role != "admin" and (target.get("role") or "") == "admin" and db.user_admins() <= 1:
        raise HTTPException(400, "至少要保留一个管理员")
    if password and len(password) < 4:
        raise HTTPException(400, "密码至少 4 位")
    if not role and not password:
        raise HTTPException(400, "没有需要更新的字段")
    db.user_update(
        username,
        role=role,
        password=auth.hash_password(password) if password else None,
    )
    return {"ok": True, "user": {"username": username,
                                 "role": db.user_role(username)}}


@router.delete("/auth/users/{username}")
async def delete_user(request: Request, username: str, response: Response):
    actor = _admin(request)
    target = db.user_get(username)
    if not target:
        raise HTTPException(404, f"用户 {username} 不存在")
    if target["username"] == actor["username"]:
        raise HTTPException(400, "不能删除当前登录的账号")
    if (target.get("role") or "") == "admin" and db.user_admins() <= 1:
        raise HTTPException(400, "至少要保留一个管理员")
    db.user_delete(username)
    if target["username"] == actor["username"]:
        response.delete_cookie(auth.COOKIE_NAME, path="/")
    return {"ok": True, "deleted": username}
