"""Streaming transport without replacing the existing renderers."""
from starlette.responses import StreamingResponse


def stream_bytes(content, mime, headers):
    def chunks():
        for start in range(0, len(content), 256 * 1024):
            yield content[start:start + 256 * 1024]

    return StreamingResponse(chunks(), media_type=mime, headers=headers)
