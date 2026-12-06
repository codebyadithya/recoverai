"""Reject oversized request bodies on selected path prefixes (pure ASGI middleware)."""
import json

from app.core.exceptions import AppError, error_body


class BodyLimitMiddleware:
    def __init__(self, app, max_bytes: int = 64 * 1024, path_prefix: str | tuple[str, ...] = ("/api/voice", "/api/outbound")):
        self.app, self.max_bytes = app, max_bytes
        self.prefix = (path_prefix,) if isinstance(path_prefix, str) else tuple(path_prefix)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith(self.prefix):
            return await self.app(scope, receive, send)
        declared = dict(scope["headers"]).get(b"content-length")
        if declared and declared.isdigit() and int(declared) > self.max_bytes:
            return await self._reject(send)

        seen = 0

        async def limited_receive():
            nonlocal seen
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > self.max_bytes:
                    raise AppError(413, "REQUEST_TOO_LARGE", "Request body is too large")
            return message

        await self.app(scope, limited_receive, send)

    async def _reject(self, send):
        body = json.dumps(error_body("REQUEST_TOO_LARGE", "Request body is too large")).encode()
        await send({"type": "http.response.start", "status": 413,
                    "headers": [(b"content-type", b"application/json"),
                                (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})
