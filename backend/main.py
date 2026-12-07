import os
from secrets import token_urlsafe
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel
from starlette.middleware.sessions import SessionMiddleware

from db import append_member, create_group, delete_group, get_group, init_db, list_groups, update_group
from schemas import GroupIn, ProfileError, ProfileIn, normalize_group
from travel import owner, router, set_user

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "")
CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET", "")
FRONTEND_ORIGIN = os.getenv("FRONTEND_ORIGIN", "http://localhost:5173").rstrip("/")
REDIRECT_URI = os.getenv("GOOGLE_REDIRECT_URI", FRONTEND_ORIGIN)
SESSION_SECRET = os.getenv("SESSION_SECRET", "")

TOKEN_URL = "https://oauth2.googleapis.com/token"
USERINFO_URL = "https://www.googleapis.com/oauth2/v3/userinfo"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(title="TripMaxxing", lifespan=lifespan)
app.add_middleware(
    SessionMiddleware,
    secret_key=SESSION_SECRET or token_urlsafe(48),
    session_cookie="tripmaxxing_session",
    same_site="lax",
    https_only=FRONTEND_ORIGIN.startswith("https://"),
    max_age=14 * 24 * 60 * 60,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[FRONTEND_ORIGIN, "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["*"],
)


def _configured() -> bool:
    return bool(CLIENT_ID and CLIENT_SECRET and SESSION_SECRET)


class GoogleCode(BaseModel):
    code: str


def _user_from_profile(profile: dict) -> dict:
    return {
        "sub": f"google-{profile['sub']}",
        "email": profile.get("email") or "",
        "name": profile.get("name") or profile.get("email") or "Google user",
        "picture": profile.get("picture") or "",
    }


def _payload(body: GroupIn) -> dict:
    try:
        return normalize_group(body)
    except ProfileError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/health")
def health():
    return {"ok": True, "google_auth": _configured()}


@router.get("/auth/config")
def auth_config():
    if not _configured():
        raise HTTPException(status_code=503, detail="config")
    return {"clientId": CLIENT_ID, "redirectUri": REDIRECT_URI}


@router.post("/auth/google/code")
async def google_code(body: GoogleCode, request: Request):
    if not _configured():
        raise HTTPException(status_code=503, detail="config")
    async with httpx.AsyncClient(timeout=15) as client:
        token_res = await client.post(
            TOKEN_URL,
            data={
                "code": body.code,
                "client_id": CLIENT_ID,
                "client_secret": CLIENT_SECRET,
                "redirect_uri": REDIRECT_URI,
                "grant_type": "authorization_code",
            },
        )
        if token_res.status_code != 200:
            raise HTTPException(status_code=400, detail="token")
        access_token = token_res.json().get("access_token")
        if not access_token:
            raise HTTPException(status_code=400, detail="token")
        user_res = await client.get(
            USERINFO_URL,
            headers={"Authorization": f"Bearer {access_token}"},
        )
        if user_res.status_code != 200:
            raise HTTPException(status_code=400, detail="profile")
        profile = user_res.json()
    if not profile.get("sub"):
        raise HTTPException(status_code=400, detail="profile")
    return set_user(request, _user_from_profile(profile))


@router.get("/auth/me")
def me(request: Request):
    owner(request)
    return {"user": request.session.get("user")}


@router.post("/auth/logout")
def logout(request: Request):
    request.session.clear()
    return {"ok": True}


@router.get("/groups")
def read_groups(request: Request):
    return list_groups(owner(request))


@router.post("/groups", status_code=201)
def post_group(body: GroupIn, request: Request):
    return create_group(_payload(body), owner(request))


@router.get("/groups/{group_id}")
def read_group(group_id: str, request: Request):
    group = get_group(group_id, owner(request))
    if group is None:
        raise HTTPException(status_code=404, detail="Group not found.")
    return group


@router.put("/groups/{group_id}")
def put_group(group_id: str, body: GroupIn, request: Request):
    group = update_group(group_id, _payload(body), owner(request))
    if group is None:
        raise HTTPException(status_code=404, detail="Group not found.")
    return group


@router.delete("/groups/{group_id}", status_code=204)
def remove_group(group_id: str, request: Request):
    if not delete_group(group_id, owner(request)):
        raise HTTPException(status_code=404, detail="Group not found.")
    return Response(status_code=204)


@router.post("/groups/{group_id}/members", status_code=201)
def post_member(group_id: str, body: ProfileIn, request: Request):
    group = append_member(group_id, owner(request), body.model_dump(), lambda value: _payload(GroupIn.model_validate(value)))
    if group is None:
        raise HTTPException(status_code=404, detail="Group not found.")
    return group


app.include_router(router)
app.include_router(router, prefix="/api", include_in_schema=False)
