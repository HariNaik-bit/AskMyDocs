"""Trust deployment metadata only behind Vercel's ingress."""
from ipaddress import ip_address, ip_network
import os

from fastapi import HTTPException
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.services.preview_controls import SharedUsage


def ingress_identity(request):
    if os.getenv("VERCEL") != "1" or os.getenv("VERCEL_ENV") != "production":
        raise HTTPException(503, "The release ingress is unavailable.")
    if request.headers.getlist("x-vercel-ip-country") != ["IN"]:
        raise HTTPException(403, "This demonstration is available to invited adults accessing it from India.")
    values = request.headers.getlist("x-vercel-forwarded-for")
    try:
        if len(values) != 1:
            raise ValueError()
        address = ip_address(values[0])
        if not address.is_global:
            raise ValueError()
    except ValueError:
        raise HTTPException(403, "The request location could not be verified.") from None
    # Avoid making per-IP limits trivial to evade within one IPv6 allocation.
    return str(ip_network(f"{address}/64", strict=False)) if address.version == 6 else str(address)


class ReleaseBoundary:
    def __init__(self, app, *, factory, settings):
        self.app = app
        self.settings = settings
        self.limits = SharedUsage(factory, "release-ip")

    async def __call__(self, scope, receive, send):
        exempt = {"/api/release-policy", "/api/documents/uploads/cleanup", "/api/auth/logout"}
        if scope["type"] != "http" or not scope["path"].startswith("/api/") or scope["path"] in exempt:
            await self.app(scope, receive, send)
            return
        try:
            request = Request(scope)
            identity = ingress_identity(request)
            scope.setdefault("state", {})["release_ip"] = identity
            await run_in_threadpool(self.limits.check, identity, self.settings.release_ip_requests_per_minute)
            if scope["path"].startswith(("/api/auth/", "/api/release/")) and scope["method"] in {"POST", "PATCH"}:
                length = request.headers.get("content-length", "")
                if not length.isdecimal() or int(length) > 16384:
                    raise HTTPException(413, "The account request is too large or has no declared size.")
        except HTTPException as error:
            await JSONResponse({"detail": error.detail}, status_code=error.status_code,
                               headers=error.headers)(scope, receive, send)
            return
        limited = scope["path"].startswith(("/api/auth/", "/api/release/"))
        total = 0
        async def bounded_receive():
            nonlocal total
            message = await receive()
            total += len(message.get("body", b""))
            if limited and total > 16384:
                raise HTTPException(413, "The account request is too large.", headers={"Cache-Control": "no-store"})
            return message
        await self.app(scope, bounded_receive, send)
