"""Sign-in with the existing De Maison Decor accounts (MongoDB users, bcrypt, 7-day session cookie).
Sessions are remembered in memory for a few minutes so every request and image does not wait for the database."""
import hashlib
import hmac
import os
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

import bcrypt
import jwt
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pymongo.errors import PyMongoError
from starlette.concurrency import run_in_threadpool

from .db import database

router = APIRouter(prefix="/api/auth")
COOKIE = "maison_session"
OPEN = ("/api/health", "/api/auth/login", "/api/auth/me", "/api/auth/logout")
_lock = threading.Lock()
_attempts, _known = {}, {}  # ip -> times; session hash -> (username, valid until)
REMEMBER = 300


def secret():
    key = os.getenv("JWT_SECRET") or os.getenv("JWT_SECRET_KEY") or ""
    if len(key) < 32:
        raise RuntimeError("JWT_SECRET must be set to a private random string of at least 32 characters")
    return key


def allowed_origins():
    defaults = ["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:8000", "http://127.0.0.1:8000"]
    extras = [s.strip().rstrip("/") for s in os.getenv("FRONTEND_ORIGINS", "").split(",") if s.strip()]
    return list(dict.fromkeys(defaults + extras))


def origin_ok(request):
    origin = request.headers.get("origin", "").rstrip("/")
    if not origin:
        return True
    return origin in allowed_origins() or urlsplit(origin).netloc == request.headers.get("host", "")


def cookie_options():
    # On Render the site (Vercel) and the server (Render) have different addresses, which needs SameSite=None.
    online = os.getenv("RENDER", "").lower() == "true"
    same_site = os.getenv("AUTH_COOKIE_SAMESITE", "none" if online else "lax").lower()
    if same_site not in ("lax", "strict", "none"):
        raise RuntimeError("AUTH_COOKIE_SAMESITE must be lax, strict, or none")
    secure = os.getenv("AUTH_COOKIE_SECURE", "true" if online else "false").lower() == "true"
    if same_site == "none" and not secure:
        raise RuntimeError("SameSite=None requires AUTH_COOKIE_SECURE=true (HTTPS)")
    return {"httponly": True, "secure": secure, "samesite": same_site, "path": "/"}


def _env_account(username, password=None):
    """The single account of the earlier studio (LOGIN_USERNAME / LOGIN_PASSWORD on Render) keeps working."""
    name, word = os.getenv("LOGIN_USERNAME", ""), os.getenv("LOGIN_PASSWORD", "")
    if not name or not word or not hmac.compare_digest(username.encode(), name.encode()):
        return False
    return password is None or hmac.compare_digest(password.encode(), word.encode())


def _hash(jti):
    return hashlib.sha256(jti.encode()).hexdigest()


def current_user(request):
    token = request.cookies.get(COOKIE)
    if not token:
        return None
    try:
        payload = jwt.decode(token, secret(), algorithms=["HS256"], options={"require": ["sub", "exp", "iat", "jti"]})
    except (jwt.PyJWTError, ValueError, TypeError):
        return None
    key, now = _hash(payload["jti"]), time.time()
    with _lock:
        hit = _known.get(key)
    if hit and hit[0] == payload["sub"] and hit[1] > now:
        return hit[0]
    session = database().sessions.find_one({"_id": key, "username": payload["sub"]})
    expiry = session and session.get("expires_at")
    if not isinstance(expiry, datetime):
        return None
    if expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=timezone.utc)
    if expiry <= datetime.now(timezone.utc):
        return None
    if not _env_account(payload["sub"]) and not database().users.find_one(
            {"username": payload["sub"], "active": True, "role": "client"}, {"_id": 1}):
        return None
    with _lock:
        _known[key] = (payload["sub"], min(now + REMEMBER, expiry.timestamp()))
    return payload["sub"]


def error(code, message):
    return JSONResponse({"detail": message}, status_code=code, headers={"Cache-Control": "no-store"})


@router.post("/login")
async def login(request: Request):
    if not origin_ok(request):
        return error(403, "Origin not allowed")
    ip = request.client.host if request.client else "unknown"
    now = time.monotonic()
    with _lock:
        recent = [t for t in _attempts.get(ip, []) if now - t < 60]
        if len(recent) >= 10:
            return error(429, "Too many attempts. Please wait a minute and try again.")
        _attempts[ip] = recent + [now]
    try:
        data = await request.json()
        username = str(data.get("username", "")).strip()
        password = str(data.get("password", ""))
        if not username or not password:
            return error(400, "Username and password are required")
        if not _env_account(username, password):
            user = await run_in_threadpool(database().users.find_one, {"username": username, "active": True, "role": "client"})
            if not user or not await run_in_threadpool(bcrypt.checkpw, password.encode(), user["password_hash"].encode()):
                return error(401, "Invalid username or password")
        now_utc = datetime.now(timezone.utc)
        expires = now_utc + timedelta(days=7)
        jti = secrets.token_urlsafe(32)
        await run_in_threadpool(database().sessions.insert_one, {"_id": _hash(jti), "username": username, "expires_at": expires})
        with _lock:
            _known[_hash(jti)] = (username, time.time() + REMEMBER)
            _attempts.pop(ip, None)
        token = jwt.encode({"sub": username, "iat": now_utc, "exp": expires, "jti": jti}, secret(), algorithm="HS256")
        response = JSONResponse({"authenticated": True, "username": username}, headers={"Cache-Control": "no-store"})
        response.set_cookie(COOKIE, token, max_age=7 * 86400, **cookie_options())
        return response
    except (ValueError, TypeError, KeyError, UnicodeError):
        return error(401, "Invalid username or password")
    except (PyMongoError, RuntimeError):
        return error(503, "Sign-in is temporarily unavailable. Please try again in a moment.")


@router.get("/me")
async def me(request: Request):
    try:
        user = await run_in_threadpool(current_user, request)
    except (PyMongoError, RuntimeError):
        return error(503, "Sign-in is temporarily unavailable.")
    if not user:
        return error(401, "Not signed in")
    return JSONResponse({"authenticated": True, "username": user}, headers={"Cache-Control": "no-store"})


@router.post("/logout")
async def logout(request: Request):
    if not origin_ok(request):
        return error(403, "Origin not allowed")
    token = request.cookies.get(COOKIE)
    if token:
        try:
            key = _hash(jwt.decode(token, secret(), algorithms=["HS256"])["jti"])
            with _lock:
                _known.pop(key, None)
            await run_in_threadpool(database().sessions.delete_one, {"_id": key})
        except (jwt.PyJWTError, PyMongoError, KeyError, RuntimeError):
            pass
    response = JSONResponse({"success": True}, headers={"Cache-Control": "no-store"})
    options = cookie_options()
    response.delete_cookie(COOKIE, path="/", secure=options["secure"], samesite=options["samesite"])
    return response


async def protect(request: Request, call_next):
    path = request.url.path
    if request.method == "OPTIONS" or not path.startswith("/api/") or path in OPEN:
        return await call_next(request)
    if request.method not in ("GET", "HEAD") and not origin_ok(request):
        return error(403, "Request origin not allowed")
    try:
        user = await run_in_threadpool(current_user, request)
    except (PyMongoError, RuntimeError):
        return error(503, "Sign-in is temporarily unavailable.")
    if not user:
        return error(401, "Please sign in again.")
    return await call_next(request)
