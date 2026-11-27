from fastapi import HTTPException


async def read_pdf_upload(request, filename):
    name = filename.replace("\\", "/").rsplit("/", 1)[-1].strip()
    if not name.lower().endswith(".pdf") or len(name) <= 4 or any(ord(c) < 32 for c in name):
        raise HTTPException(422, "Provide a valid .pdf filename.")
    if request.headers.get("content-type", "").split(";", 1)[0].lower() != "application/pdf":
        raise HTTPException(415, "Send the PDF as an application/pdf request body.")
    data = bytearray()
    limit = request.app.state.settings.max_pdf_mb * 1024 * 1024
    async for block in request.stream():
        if len(data) + len(block) > limit:
            raise HTTPException(413, f"PDFs must be at most {request.app.state.settings.max_pdf_mb} MB.")
        data.extend(block)
    return name, bytes(data)
