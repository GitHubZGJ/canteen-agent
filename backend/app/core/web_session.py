"""浏览器使用同源 HttpOnly Cookie。脚本和本机服务沿用显式 Bearer 凭据。"""
from fastapi import Request, Response

from app.core.config import is_loopback, settings
from app.core.exceptions import ERR_FORBIDDEN, BizException

COOKIE = "canteen_session"
COOKIE_PATH = "/api/"


def browser_request(request: Request) -> bool:
    """只接受同源浏览器发出的自定义头。验证实际 Host，不信任任意转发头。"""
    headers = request.headers
    clients = headers.getlist("x-canteen-client")
    if not clients:
        return False
    if (clients != ["web"] or "authorization" in headers
            or len(headers.getlist("host")) != 1
            or len(headers.getlist("origin")) > 1
            or headers.get("sec-fetch-site", "same-origin") != "same-origin"):
        raise BizException(ERR_FORBIDDEN, "浏览器会话来源无效", 403)
    origin = headers.get("origin")
    authority = headers["host"].lower()
    # TLS 代理可终止 HTTPS，后端只能看到 HTTP。远程站点始终发 Secure Cookie。
    origins = {"https://" + authority}
    if request.url.scheme == "http" and is_loopback(request.url.hostname):
        origins.add("http://" + authority)
    if (origin is not None and origin.lower() not in origins) or (
        request.method not in ("GET", "HEAD") and not origin
    ):
        raise BizException(ERR_FORBIDDEN, "请使用同源 HTTPS 或本机回环地址登录", 403)
    return True


def write_cookie(request: Request, response: Response, token: str | None) -> None:
    secure = (not is_loopback(request.url.hostname) or request.url.scheme == "https"
              or request.headers.get("origin", "").lower().startswith("https://"))
    if token is None:
        response.delete_cookie(COOKIE, path=COOKIE_PATH, secure=secure, httponly=True, samesite="strict")
    else:
        response.set_cookie(COOKIE, token, max_age=settings.jwt_expire_hours * 3600,
                            path=COOKIE_PATH, secure=secure, httponly=True, samesite="strict")
