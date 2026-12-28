"""在 JSON 和 multipart 解析之前限制请求大小，覆盖直连服务及分块传输。"""
import json

from starlette.responses import JSONResponse

from app.core.exceptions import ERR_PARAM

MAX_JSON_BYTES = 128 * 1024
MAX_FORM_BYTES = 6 * 1024 * 1024
MAX_QUERY_BYTES = 8192


def unique_object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("JSON 字段重复")
    return obj


def checked_json(raw: bytes | bytearray | str):
    if not isinstance(raw, str):
        raw = raw.decode("utf-8-sig")
    value = json.loads(raw, object_pairs_hook=unique_object)
    # 不允许非有限数或无效 Unicode 进入日志、数据库和 SSE。
    json.dumps(value, ensure_ascii=False, allow_nan=False).encode()
    return value


class RequestLimits:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "")
        if scope["type"] != "http" or not path.startswith("/api/"):
            return await self.app(scope, receive, send)

        async def reject(status, message):
            response = JSONResponse({"code": ERR_PARAM, "msg": message, "data": None},
                                    status_code=status, headers={"Cache-Control": "no-store"})
            await response(scope, receive, send)

        if len(scope.get("query_string", b"")) > MAX_QUERY_BYTES:
            return await reject(414, "查询参数过长")
        if scope["method"] not in ("POST", "PUT", "PATCH", "DELETE"):
            return await self.app(scope, receive, send)

        upload = path.rstrip("/") == "/api/data/import"
        budget = MAX_FORM_BYTES if upload else MAX_JSON_BYTES
        headers = scope["headers"]
        lengths = [v for k, v in headers if k == b"content-length"]
        types = [v.split(b";", 1)[0].lower().strip() for k, v in headers if k == b"content-type"]
        if (len(types) > 1 or len(lengths) > 1
                or (lengths and (len(lengths[0]) > 19 or not lengths[0].isdigit()
                                 or any(k == b"transfer-encoding" for k, _ in headers)))):
            return await reject(400, "请求头格式无效")
        if any(k == b"content-encoding" and v.lower() != b"identity" for k, v in headers):
            return await reject(415, "不支持压缩请求体")
        if lengths and int(lengths[0]) > budget:
            return await reject(413, "请求体超过大小上限")

        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            if len(body) + len(chunk) > budget:
                return await reject(413, "请求体超过大小上限")
            body.extend(chunk)
            if not message.get("more_body", False):
                break
        if lengths and len(body) != int(lengths[0]):
            return await reject(400, "请求体长度不一致")
        if upload and types != [b"multipart/form-data"]:
            return await reject(415, "CSV 导入须使用 multipart/form-data")
        if body and not upload:
            if types and not (types[0] == b"application/json" or
                              (types[0].startswith(b"application/") and types[0].endswith(b"+json"))):
                return await reject(415, "请求体须为 JSON")
            try:
                checked_json(body)
            except (ValueError, RecursionError, OverflowError):
                return await reject(400, "JSON 格式无效，字段不能重复且数值必须有限")

        pending = True

        async def replay():
            nonlocal pending
            if pending:
                pending = False
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            # SSE 仍需接收客户端断开事件。
            return await receive()

        await self.app(scope, replay, send)
