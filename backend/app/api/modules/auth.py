"""认证接口：登录、恢复身份和退出当前会话。"""
from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.response import ok
from app.core.security import session_fingerprint
from app.core.web_session import browser_request, write_cookie
from app.models.user import User
from app.schemas.auth import LoginRequest
from app.services import auth_service

router = APIRouter(prefix="/api/auth", tags=["认证"])


@router.post("/login")
def login(body: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    browser = browser_request(request)
    result = auth_service.login(db, body.username, body.password)
    response.headers["Cache-Control"] = "no-store"
    if browser:
        token = result.pop("token")
        write_cookie(request, response, token)
        result["context"] = session_fingerprint(token)
    return ok(result)


@router.get("/me")
def me(request: Request, response: Response, user: User = Depends(get_current_user)):
    data = {"id": user.id, "username": user.username, "role": user.role}
    response.headers["Cache-Control"] = "no-store"
    proof = request.state.session_proof
    if proof.browser:
        data["context"] = proof.fingerprint
    return ok(data)


@router.post("/logout", dependencies=[Depends(get_current_user)])
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    proof = request.state.session_proof
    auth_service.logout(db, proof)
    response.headers["Cache-Control"] = "no-store"
    if proof.browser:
        write_cookie(request, response, None)
    return ok()
