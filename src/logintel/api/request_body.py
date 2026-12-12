"""Bound uncompressed JSON before FastAPI buffers and validates it."""

from fastapi import Request
from fastapi.routing import APIRoute
from starlette.exceptions import HTTPException

from logintel.api.errors import ApiError


class BoundedJSONRoute(APIRoute):
    def body_limit(self, request: Request) -> int:
        raise NotImplementedError

    def get_route_handler(self):
        handler = super().get_route_handler()

        async def limited(request: Request):
            content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
            if (content_type != "application/json" or
                    request.headers.get("content-encoding", "identity").lower() != "identity"):
                raise ApiError(415, "unsupported_media", "Use an uncompressed application/json request")
            limit = self.body_limit(request)
            declared = request.headers.get("content-length", "")
            if declared.isascii() and declared.isdecimal():
                digits = declared.lstrip("0") or "0"
                if len(digits) > len(str(limit)) or int(digits) > limit:
                    raise HTTPException(413)
            received = 0

            async def receive():
                nonlocal received
                message = await request.receive()
                if message["type"] == "http.request":
                    received += len(message.get("body", b""))
                    if received > limit:
                        raise HTTPException(413)
                return message

            return await handler(Request(request.scope, receive))

        return limited
