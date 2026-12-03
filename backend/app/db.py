"""SQLite persistence: KV cache, livery registry, flight->reg history."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from typing import Any

from . import config

_lock = threading.RLock()
_conn: sqlite3.Connection | None = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS kv_cache (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL,
  expires_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS liveries (
  reg TEXT PRIMARY KEY,
  airline TEXT DEFAULT '',
  aircraft TEXT DEFAULT '',
  livery TEXT NOT NULL,
  notes TEXT DEFAULT '',
  verified INTEGER DEFAULT 0,
  updated TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS flight_reg_history (
  flight_no TEXT NOT NULL,
  reg TEXT NOT NULL,
  aircraft TEXT DEFAULT '',
  airline TEXT DEFAULT '',
  hits INTEGER DEFAULT 1,
  first_seen REAL NOT NULL,
  last_seen REAL NOT NULL,
  PRIMARY KEY (flight_no, reg)
);
CREATE TABLE IF NOT EXISTS provider_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  provider TEXT NOT NULL,
  ok INTEGER NOT NULL,
  ms INTEGER NOT NULL,
  message TEXT DEFAULT '',
  created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS users (
  username TEXT PRIMARY KEY,
  password TEXT NOT NULL,
  updated REAL NOT NULL,
  role TEXT DEFAULT 'admin',
  created_at REAL DEFAULT 0,
  last_login REAL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS api_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  provider TEXT DEFAULT '',
  method TEXT DEFAULT 'GET',
  url TEXT DEFAULT '',
  status INTEGER DEFAULT 0,
  ok INTEGER NOT NULL,
  ms INTEGER DEFAULT 0,
  bytes INTEGER DEFAULT 0,
  ctx TEXT DEFAULT '',
  error TEXT DEFAULT '',
  created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_api_log_created ON api_log(created_at);
CREATE TABLE IF NOT EXISTS spots (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  iata TEXT NOT NULL,
  name TEXT NOT NULL,
  lat REAL NOT NULL,
  lon REAL NOT NULL,
  runway TEXT DEFAULT '',
  side TEXT DEFAULT '',
  notes TEXT DEFAULT '',
  best_time TEXT DEFAULT '',
  created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_spots_iata ON spots(iata);
"""


def conn() -> sqlite3.Connection:
    global _conn
    with _lock:
        if _conn is None:
            config.ensure_dirs()
            _conn = sqlite3.connect(config.DB_PATH, check_same_thread=False)
            _conn.row_factory = sqlite3.Row
            _conn.execute("PRAGMA journal_mode=WAL")
            _conn.executescript(SCHEMA)
            _migrate(_conn)
            _seed_liveries(_conn)
            _conn.commit()
        return _conn


def _migrate(c: sqlite3.Connection) -> None:
    """Add columns introduced after the first release (SQLite has no IF NOT EXISTS)."""
    cols = {row["name"] for row in c.execute("PRAGMA table_info(users)").fetchall()}
    for name, ddl in (
        # pre-role installs only ever had one account: keep it as the admin
        ("role", "ALTER TABLE users ADD COLUMN role TEXT DEFAULT 'admin'"),
        ("created_at", "ALTER TABLE users ADD COLUMN created_at REAL DEFAULT 0"),
        ("last_login", "ALTER TABLE users ADD COLUMN last_login REAL DEFAULT 0"),
    ):
        if name not in cols:
            c.execute(ddl)


def _seed_liveries(c: sqlite3.Connection) -> None:
    """First boot only: import the curated seed registry shipped with the app."""
    have = c.execute("SELECT COUNT(*) FROM liveries").fetchone()[0]
    if have:
        return
    seed_path = config.STATIC_DATA_DIR / "liveries.seed.json"
    if not seed_path.exists():
        return
    try:
        seed = json.loads(seed_path.read_text(encoding="utf-8"))
    except ValueError:
        return
    for reg, info in seed.items():
        c.execute(
            "INSERT OR REPLACE INTO liveries(reg,airline,aircraft,livery,notes,verified,updated)"
            " VALUES(?,?,?,?,?,?,?)",
            (
                reg.upper(),
                info.get("airline", ""),
                info.get("aircraft", ""),
                info.get("livery", "特殊涂装"),
                info.get("notes", ""),
                1,
                info.get("updated", ""),
            ),
        )


# ---------------------------------------------------------------- KV cache
def cache_get(key: str, max_age: int = 0) -> Any | None:
    """Return a cached value.

    ``max_age=0`` means only a fresh (not yet expired) entry is returned.
    ``max_age>0`` additionally accepts an entry expired by at most that many
    seconds — used as a stale fallback when the upstream is temporarily down.
    """
    row = conn().execute(
        "SELECT value, expires_at FROM kv_cache WHERE key=?", (key,)
    ).fetchone()
    if not row:
        return None
    age = time.time() - row["expires_at"]
    if age > 0:
        if max_age <= 0 or age > max_age:
            cache_delete(key)
            return None
    try:
        return json.loads(row["value"])
    except ValueError:
        return None


def cache_set(key: str, value: Any, ttl: int) -> None:
    now = time.time()
    c = conn()
    c.execute(
        "INSERT OR REPLACE INTO kv_cache(key,value,expires_at) VALUES(?,?,?)",
        (key, json.dumps(value, ensure_ascii=False), now + max(ttl, 1)),
    )
    c.commit()


def cache_delete(key: str) -> None:
    c = conn()
    c.execute("DELETE FROM kv_cache WHERE key=?", (key,))
    c.commit()


def cache_purge(all_entries: bool = True) -> int:
    c = conn()
    if all_entries:
        cur = c.execute("DELETE FROM kv_cache")
    else:
        cur = c.execute("DELETE FROM kv_cache WHERE expires_at < ?", (time.time(),))
    c.commit()
    return cur.rowcount


# ---------------------------------------------------------------- liveries
def liveries_all(q: str = "") -> list[dict]:
    sql = "SELECT * FROM liveries"
    args: tuple = ()
    if q:
        like = f"%{q.upper()}%"
        sql += " WHERE UPPER(reg) LIKE ? OR UPPER(livery) LIKE ? OR UPPER(airline) LIKE ?"
        args = (like, like, like)
    sql += " ORDER BY updated DESC, reg"
    return [dict(r) for r in conn().execute(sql, args).fetchall()]


def livery_get(reg: str) -> dict | None:
    row = conn().execute("SELECT * FROM liveries WHERE reg=?", (reg.upper(),)).fetchone()
    return dict(row) if row else None


def livery_map(regs: list[str]) -> dict[str, dict]:
    regs = [r.upper() for r in regs if r]
    if not regs:
        return {}
    marks = ",".join("?" * len(regs))
    rows = conn().execute(f"SELECT * FROM liveries WHERE reg IN ({marks})", regs).fetchall()
    return {r["reg"]: dict(r) for r in rows}


def livery_upsert(data: dict) -> dict:
    reg = (data.get("reg") or "").upper().strip()
    if not reg:
        raise ValueError("reg is required")
    c = conn()
    c.execute(
        "INSERT INTO liveries(reg,airline,aircraft,livery,notes,verified,updated)"
        " VALUES(?,?,?,?,?,?,?)"
        " ON CONFLICT(reg) DO UPDATE SET airline=excluded.airline,"
        " aircraft=excluded.aircraft, livery=excluded.livery, notes=excluded.notes,"
        " verified=excluded.verified, updated=excluded.updated",
        (
            reg,
            data.get("airline", ""),
            data.get("aircraft", ""),
            data.get("livery") or "特殊涂装",
            data.get("notes", ""),
            1 if data.get("verified") else 0,
            data.get("updated") or time.strftime("%Y-%m-%d"),
        ),
    )
    c.commit()
    return livery_get(reg) or {}


def livery_delete(reg: str) -> bool:
    c = conn()
    cur = c.execute("DELETE FROM liveries WHERE reg=?", (reg.upper(),))
    c.commit()
    return cur.rowcount > 0


# ------------------------------------------------------- flight -> reg history
def remember_flight(flight_no: str, reg: str, aircraft: str = "", airline: str = "") -> None:
    flight_no, reg = (flight_no or "").upper(), (reg or "").upper()
    if not flight_no or not reg:
        return
    now = time.time()
    c = conn()
    c.execute(
        "INSERT INTO flight_reg_history(flight_no,reg,aircraft,airline,hits,first_seen,last_seen)"
        " VALUES(?,?,?,?,1,?,?)"
        " ON CONFLICT(flight_no,reg) DO UPDATE SET hits=hits+1, last_seen=excluded.last_seen,"
        " aircraft=excluded.aircraft, airline=excluded.airline",
        (flight_no, reg, aircraft or "", airline or "", now, now),
    )
    c.commit()


def predict_regs(flight_nos: list[str], days: int = 45) -> dict[str, dict]:
    """Most recent airframe seen carrying each flight number."""
    flight_nos = [f.upper() for f in flight_nos if f]
    if not flight_nos:
        return {}
    since = time.time() - days * 86400
    marks = ",".join("?" * len(flight_nos))
    rows = conn().execute(
        f"SELECT flight_no, reg, aircraft, airline, hits, last_seen FROM flight_reg_history"
        f" WHERE flight_no IN ({marks}) AND last_seen >= ?"
        f" ORDER BY last_seen DESC",
        (*flight_nos, since),
    ).fetchall()
    out: dict[str, dict] = {}
    for r in rows:  # rows are newest-first; keep the first per flight
        out.setdefault(r["flight_no"], dict(r))
    return out


# ---------------------------------------------------------------- provider log
def log_provider(provider: str, ok: bool, ms: int, message: str = "") -> None:
    c = conn()
    c.execute(
        "INSERT INTO provider_log(provider,ok,ms,message,created_at) VALUES(?,?,?,?,?)",
        (provider, 1 if ok else 0, int(ms), (message or "")[:400], time.time()),
    )
    c.execute("DELETE FROM provider_log WHERE id < (SELECT MAX(id) - 500 FROM provider_log)")
    c.commit()


def provider_stats() -> dict[str, dict]:
    rows = conn().execute(
        "SELECT provider, ok, ms, created_at FROM provider_log ORDER BY id DESC LIMIT 200"
    ).fetchall()
    out: dict[str, dict] = {}
    for r in rows:
        s = out.setdefault(r["provider"], {"ok": 0, "fail": 0, "last_ms": 0, "last_at": 0})
        if r["ok"]:
            s["ok"] += 1
        else:
            s["fail"] += 1
        if not s["last_at"]:
            s["last_at"] = r["created_at"]
            s["last_ms"] = r["ms"]
    return out


# ---------------------------------------------------------------- users
def user_get(username: str) -> dict | None:
    row = conn().execute(
        "SELECT * FROM users WHERE username=?", ((username or "").strip(),)
    ).fetchone()
    return dict(row) if row else None


def user_count() -> int:
    return int(conn().execute("SELECT COUNT(*) FROM users").fetchone()[0])


def user_set(username: str, password: str, role: str | None = None) -> None:
    """Create or update an account.

    ``role=None`` keeps the existing role — rotating a password must never
    silently demote the account (that bug locked people out of user management).
    """
    username = (username or "").strip()
    c = conn()
    existing = c.execute("SELECT role FROM users WHERE username=?", (username,)).fetchone()
    if role is None:
        role = (existing["role"] if existing else None) or "viewer"
    c.execute(
        "INSERT INTO users(username,password,updated,role,created_at) VALUES(?,?,?,?,?)"
        " ON CONFLICT(username) DO UPDATE SET password=excluded.password,"
        " updated=excluded.updated, role=excluded.role",
        (username, password, time.time(), role, time.time()),
    )
    c.commit()


def user_list() -> list[dict]:
    rows = conn().execute(
        "SELECT username, role, created_at, last_login, updated FROM users"
        " ORDER BY CASE role WHEN 'admin' THEN 0 ELSE 1 END, username"
    ).fetchall()
    return [dict(r) for r in rows]


def user_role(username: str) -> str:
    row = conn().execute("SELECT role FROM users WHERE username=?",
                         ((username or "").strip(),)).fetchone()
    return (row["role"] or "viewer") if row else ""


def user_update(username: str, *, role: str | None = None,
                password: str | None = None) -> bool:
    sets, args = [], []
    if role:
        sets.append("role=?, updated=?")
        args.extend([role, time.time()])
    if password:
        sets.append("password=?, updated=?")
        args.extend([password, time.time()])
    if not sets:
        return False
    args.append((username or "").strip())
    cur = conn().execute(f"UPDATE users SET {', '.join(sets)} WHERE username=?", args)
    conn().commit()
    return cur.rowcount > 0


def user_delete(username: str) -> bool:
    c = conn()
    cur = c.execute("DELETE FROM users WHERE username=?", ((username or "").strip(),))
    c.commit()
    return cur.rowcount > 0


def user_admins() -> int:
    return int(conn().execute(
        "SELECT COUNT(*) FROM users WHERE role='admin'"
    ).fetchone()[0])


def user_touch(username: str) -> None:
    conn().execute("UPDATE users SET last_login=? WHERE username=?",
                   (time.time(), (username or "").strip()))
    conn().commit()


def user_rename(old: str, new: str, password: str) -> bool:
    c = conn()
    cur = c.execute(
        "UPDATE users SET username=?, password=?, updated=? WHERE username=?",
        ((new or "").strip(), password, time.time(), (old or "").strip()),
    )
    c.commit()
    return cur.rowcount > 0


# ---------------------------------------------------------------- api log
def log_api(provider: str, method: str, url: str, status: int, ok: bool, ms: int,
            size: int = 0, ctx: str = "", error: str = "") -> None:
    try:
        c = conn()
        c.execute(
            "INSERT INTO api_log(provider,method,url,status,ok,ms,bytes,ctx,error,created_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,?)",
            (provider or "", method or "GET", (url or "")[:500], int(status or 0),
             1 if ok else 0, int(ms or 0), int(size or 0), (ctx or "")[:120],
             (error or "")[:300], time.time()),
        )
        c.execute("DELETE FROM api_log WHERE id < (SELECT MAX(id) - 3000 FROM api_log)")
        c.commit()
    except Exception:  # noqa: BLE001 - logging must never break a request
        pass


def api_logs(provider: str = "", only_error: bool = False, q: str = "",
             limit: int = 100, offset: int = 0) -> dict:
    where, args = [], []
    if provider:
        where.append("provider=?")
        args.append(provider)
    if only_error:
        where.append("ok=0")
    if q:
        like = f"%{q}%"
        where.append("(url LIKE ? OR ctx LIKE ? OR error LIKE ?)")
        args += [like, like, like]
    clause = (" WHERE " + " AND ".join(where)) if where else ""
    c = conn()
    total = int(c.execute(f"SELECT COUNT(*) FROM api_log{clause}", args).fetchone()[0])
    rows = c.execute(
        f"SELECT * FROM api_log{clause} ORDER BY id DESC LIMIT ? OFFSET ?",
        (*args, max(1, min(int(limit), 500)), max(0, int(offset))),
    ).fetchall()
    return {"total": total, "items": [dict(r) for r in rows]}


def api_log_stats() -> dict:
    c = conn()
    since = time.time() - 3600
    row = c.execute(
        "SELECT COUNT(*) AS n, SUM(CASE WHEN ok=0 THEN 1 ELSE 0 END) AS fails,"
        " AVG(ms) AS avg_ms FROM api_log WHERE created_at >= ?", (since,)
    ).fetchone()
    by_provider = c.execute(
        "SELECT provider, COUNT(*) AS n, SUM(CASE WHEN ok=0 THEN 1 ELSE 0 END) AS fails,"
        " AVG(ms) AS avg_ms FROM api_log WHERE created_at >= ? GROUP BY provider"
        " ORDER BY n DESC", (since,)
    ).fetchall()
    return {
        "last_hour": {
            "requests": int(row["n"] or 0),
            "fails": int(row["fails"] or 0),
            "avg_ms": int(row["avg_ms"] or 0),
        },
        "providers": [dict(r) for r in by_provider],
        "total": int(c.execute("SELECT COUNT(*) FROM api_log").fetchone()[0]),
    }


def api_log_clear() -> int:
    c = conn()
    cur = c.execute("DELETE FROM api_log")
    c.commit()
    return cur.rowcount


# ---------------------------------------------------------------- custom spots
def spot_list(iata: str) -> list[dict]:
    return [dict(r) for r in conn().execute(
        "SELECT * FROM spots WHERE UPPER(iata)=? ORDER BY id", (iata.upper(),)
    ).fetchall()]


def spot_add(iata: str, name: str, lat: float, lon: float, runway: str = "",
             side: str = "", notes: str = "", best_time: str = "") -> dict:
    c = conn()
    cur = c.execute(
        "INSERT INTO spots(iata,name,lat,lon,runway,side,notes,best_time,created_at)"
        " VALUES(?,?,?,?,?,?,?,?,?)",
        (iata.upper(), name.strip(), float(lat), float(lon), runway, side, notes,
         best_time, time.time()),
    )
    c.commit()
    return dict(c.execute("SELECT * FROM spots WHERE id=?", (cur.lastrowid,)).fetchone())


def spot_delete(spot_id: int) -> bool:
    c = conn()
    cur = c.execute("DELETE FROM spots WHERE id=?", (int(spot_id),))
    c.commit()
    return cur.rowcount > 0
