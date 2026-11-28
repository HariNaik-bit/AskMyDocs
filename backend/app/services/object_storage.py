"""Owner-scoped PDFs in Supabase's private Storage API."""
import re
from urllib.parse import urlsplit
from uuid import UUID

import httpx


class SupabasePDFStorage:
    def __init__(self, origin: str, bucket: str, server_key: str, *, max_bytes: int,
                 transport=None):
        url = urlsplit(origin)
        if (url.scheme != "https" or not re.fullmatch(r"[a-z0-9-]{1,63}\.supabase\.co", url.netloc)
                or url.path not in {"", "/"} or url.query or url.fragment):
            raise ValueError("Use the Supabase project HTTPS origin.")
        if not re.fullmatch(r"[a-z0-9-]{1,63}", bucket):
            raise ValueError("Use a private bucket with a lowercase, URL-safe name.")
        if not server_key or server_key.startswith("sb_publishable_") or max_bytes < 1:
            raise ValueError("A server-side Supabase key and a positive PDF limit are required.")
        self.bucket = bucket
        self.scope = f"{origin.rstrip('/')}/{bucket}"
        self.max_bytes = max_bytes
        headers = {"apikey": server_key}
        if not server_key.startswith("sb_secret_"):
            headers["Authorization"] = f"Bearer {server_key}"
        self._client = httpx.Client(
            base_url=origin.rstrip("/") + "/storage/v1/",
            headers=headers,
            timeout=httpx.Timeout(20, connect=5),
            follow_redirects=False,
            trust_env=False,
            transport=transport,
        )

    @staticmethod
    def _key(owner: UUID, item: UUID) -> str:
        return f"{owner.hex}/{item.hex}.pdf"

    def close(self):
        self._client.close()

    def require_private_bucket(self):
        metadata = self._request("GET", f"bucket/{self.bucket}")
        try:
            payload = metadata.json()
        except ValueError:
            raise OSError("Unable to verify document storage privacy.") from None
        if not isinstance(payload, dict) or payload.get("public") is not False:
            raise OSError("The document storage bucket must be private.")

    def write(self, owner: UUID, item: UUID, content: bytes):
        if len(content) > self.max_bytes:
            raise OSError("PDF exceeds the configured storage limit.")
        self.require_private_bucket()
        key = self._key(owner, item)
        self._request("POST", f"object/{self.bucket}/{key}", content=content,
                      headers={"Content-Type": "application/pdf", "cache-control": "no-store",
                               "x-upsert": "false"})

    def read(self, owner: UUID, item: UUID) -> bytes:
        key = self._key(owner, item)
        try:
            with self._client.stream("GET", f"object/authenticated/{self.bucket}/{key}",
                                     headers={"Cache-Control": "no-store"}) as response:
                if response.status_code == 404:
                    raise FileNotFoundError("Stored PDF was not found.")
                response.raise_for_status()
                content = bytearray()
                for chunk in response.iter_bytes(chunk_size=64 * 1024):
                    if len(content) + len(chunk) > self.max_bytes:
                        raise OSError("Stored PDF exceeds the configured storage limit.")
                    content.extend(chunk)
                return bytes(content)
        except httpx.HTTPError:
            raise OSError("Private PDF storage is temporarily unavailable.") from None

    def delete(self, owner: UUID, item: UUID):
        self._request("DELETE", f"object/{self.bucket}", json={"prefixes": [self._key(owner, item)]})

    def _request(self, method, path, **kwargs):
        try:
            response = self._client.request(method, path, **kwargs)
            response.raise_for_status()
            return response
        except httpx.HTTPError:
            raise OSError("Private PDF storage is temporarily unavailable.") from None
