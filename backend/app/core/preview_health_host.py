"""Keep the generated Preview hostname limited to the smoke-check routes."""
import os
import re

from starlette.middleware.trustedhost import TrustedHostMiddleware


def deployment_health_host(*, production=False) -> str | None:
    if os.getenv("VERCEL") == "1" and os.getenv("VERCEL_ENV") == ("production" if production else "preview"):
        hostname = os.getenv("VERCEL_URL", "")
        if re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.vercel\.app", hostname):
            return hostname
    return None


class PreviewHealthHostMiddleware:
    def __init__(self, app, *, allowed_hosts, deployment_host):
        self.normal = TrustedHostMiddleware(app, allowed_hosts=allowed_hosts)
        self.health = TrustedHostMiddleware(app, allowed_hosts=[*allowed_hosts, deployment_host],
                                            www_redirect=False)

    async def __call__(self, scope, receive, send):
        if (scope["type"] == "http" and scope["method"] == "GET"
                and scope["path"] in {"/health", "/ready"}):
            await self.health(scope, receive, send)
        else:
            await self.normal(scope, receive, send)
