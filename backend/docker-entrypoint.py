#!/usr/bin/env python3
"""Container entrypoint: fix bind-mount ownership, then drop privileges.

The app runs as a non-root user (default 10001), but bind-mounted data
directories are created by the host/dockerd and often belong to root or to a
different UID. That mismatch is the classic "Permission denied: /data/photos"
crash loop.

This script starts as root (the image no longer sets USER), makes /data and
/data writable by APP_UID/APP_GID, then execs the server as that user. When
the container is already started with a non-root user (compose ``user:``), it
simply execs through.

Env: APP_UID / APP_GID (default 10001), LT_DATA_DIR (/data).
"""
from __future__ import annotations

import os
import sys

DEFAULT_UID = 10001
DEFAULT_GID = 10001


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name) or default)
    except (TypeError, ValueError):
        return default


def _wrong_owner(path: str, uid: int, gid: int, sample: int = 40) -> bool:
    try:
        st = os.stat(path)
    except OSError:
        return False
    if st.st_uid != uid or st.st_gid != gid:
        return True
    try:
        names = os.listdir(path)[:sample]
    except OSError:
        return False
    for name in names:
        try:
            s = os.stat(os.path.join(path, name))
        except OSError:
            continue
        if s.st_uid != uid or s.st_gid != gid:
            return True
    return False


def _chown_tree(path: str, uid: int, gid: int) -> None:
    for root, _dirs, files in os.walk(path, topdown=True):
        try:
            os.chown(root, uid, gid)
        except OSError:
            continue
        for name in files:
            try:
                os.chown(os.path.join(root, name), uid, gid)
            except OSError:
                pass


def main() -> int:
    if not hasattr(os, "getuid") or os.getuid() != 0:
        # already unprivileged (compose `user:`), nothing to fix here
        return _exec()

    uid, gid = _int("APP_UID", DEFAULT_UID), _int("APP_GID", DEFAULT_GID)
    data_dir = os.environ.get("LT_DATA_DIR") or "/data"
    for path in (data_dir,):
        if not os.path.isdir(path):
            continue
        if _wrong_owner(path, uid, gid):
            _chown_tree(path, uid, gid)

    os.environ.setdefault("HOME", data_dir)
    try:
        os.setgroups([])
        os.setgid(gid)
        os.setuid(uid)
    except OSError as exc:  # pragma: no cover - only inside a container
        print(f"[entrypoint] 无法切换到 {uid}:{gid} — {exc}", file=sys.stderr)
        return 1

    print(f"[entrypoint] uid={uid} gid={gid} data={data_dir}", flush=True)
    return _exec()


def _exec() -> int:
    args = sys.argv[1:]
    if not args:
        print("[entrypoint] 没有要执行的命令", file=sys.stderr)
        return 2
    os.execvp(args[0], args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
