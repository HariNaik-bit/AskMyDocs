"""Opt-in end-to-end check for approved Hostless and Vercel release URLs."""
from argparse import ArgumentParser
from getpass import getpass
import json
from pathlib import Path
import re
from time import monotonic

import httpx
import pymupdf

LIMIT = 10 * 1024 * 1024
FACT = "The Polaris orbiter calibration code is 7319."
STATE = Path(__file__).resolve().parents[1] / ".tools" / "hostless-release-smoke.json"
SESSION = "X-AskMyDocs-Session"
COOKIE = "askmydocs_refresh"
DOCUMENTS = "/api/documents"


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def synthetic_pdf(scanned_pages):
    with pymupdf.open() as raster, pymupdf.open() as document:
        document.new_page().insert_text((72, 72), "AskMyDocs synthetic release fixture.")
        page = raster.new_page()
        page.insert_text((70, 90), FACT, fontsize=14)
        for _ in range(scanned_pages):
            target = document.new_page()
            target.insert_image(target.rect, pixmap=page.get_pixmap(dpi=150))
        original = document.tobytes(deflate=True)

    # A PDF comment between the trailer and startxref pads the transport body
    # without moving referenced objects or putting the EOF outside its search window.
    marker = original.rfind(b"startxref")
    require(marker >= 0 and len(original) < LIMIT, "Could not construct the 10 MiB fixture.")
    lines, rest = divmod(LIMIT - len(original), 64)
    padding = (b"%" + b"x" * 62 + b"\n") * lines
    if rest:
        padding += b"\n" if rest == 1 else b"%" + b"x" * (rest - 2) + b"\n"
    return original[:marker] + padding + original[marker:]


def expect(response, status, operation):
    require(response.status_code == status, f"{operation}: expected HTTP {status}, got {response.status_code}.")


def authenticate(client, *, create, label):
    email = input(f"{label} synthetic account email: ").strip()
    password = getpass(f"{label} synthetic account password (hidden): ")
    credentials = {"email": email, "password": password}
    if create:
        expect(client.post("/api/auth/register", json={
            **credentials, "full_name": "Synthetic Release Check", "confirm_password": password,
        }), 201, f"{label} signup")
    response = client.post("/api/auth/login", json=credentials)
    expect(response, 200, f"{label} login")
    cookie = response.headers.get("set-cookie", "").lower()
    require(all(value in cookie for value in (COOKIE, "httponly", "secure", "samesite=lax", "path=/api/auth")),
            "The proxied login did not issue the expected secure session cookie.")
    previous = client.cookies.get(COOKIE)
    response = client.post("/api/auth/refresh")
    expect(response, 200, f"{label} refresh")
    refreshed = client.cookies.get(COOKIE)
    require(previous and refreshed and previous != refreshed, "Refresh cookie did not rotate.")
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def check_document(owner, other, owner_auth, other_auth, doc_id):
    preview = f"{DOCUMENTS}/{doc_id}/preview?page=2"
    expect(other.get(preview, headers=other_auth), 404, "Cross-account PDF preview")
    expect(other.get(preview), 401, "Unauthenticated PDF preview")
    image = owner.get(preview, headers=owner_auth)
    expect(image, 200, "Owner cited page preview")
    require(image.headers.get("content-type", "").startswith("image/png"), "Expected a PNG preview.")
    search = owner.post(f"{DOCUMENTS}/search", headers=owner_auth, json={
        "query": "What is the Polaris orbiter calibration code?", "document_ids": [doc_id],
    })
    expect(search, 200, "FAISS search")
    require(any(match["page"] >= 2 and "7319" in match["excerpt"] for match in search.json()),
            "FAISS did not retrieve the OCR fact.")


def stream_answer(client, auth, doc_id):
    started = monotonic()
    with client.stream("POST", "/api/chat/stream", headers={**auth, "Accept": "text/event-stream"}, json={
        "question": "What is the Polaris orbiter calibration code?",
        "document_ids": [doc_id],
    }) as stream:
        expect(stream, 200, "SSE connection")
        require(stream.headers.get("content-type", "").startswith("text/event-stream"), "Expected SSE response.")
        stage, first = None, None
        for line in stream.iter_lines():
            if line.startswith("event: "):
                stage = line[7:]
            elif line.startswith("data: "):
                if stage == "progress" and first is None:
                    first = monotonic() - started
                if stage == "error":
                    raise SystemExit("AskMyDocs sent an SSE error event. Check provider readiness and quota.")
                if stage == "final":
                    elapsed = monotonic() - started
                    require(first is not None and first < 120 and elapsed - first > 0.05,
                            "Progress was missing or appeared buffered until the final event.")
                    print(f"SSE first event {first:.2f}s, final event {elapsed:.2f}s")
                    return json.loads(line[6:])
        raise SystemExit("SSE closed before the final event.")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--frontend", required=True)
    parser.add_argument("--backend", required=True)
    parser.add_argument("--scanned-pages", type=int, choices=range(1, 13), default=12)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--live", action="store_true", help="Run approved synthetic cloud checks.")
    mode.add_argument("--after-restart", action="store_true", help="Confirm persistence on the same approved release.")
    args = parser.parse_args()
    require(re.fullmatch(r"https://[a-z0-9-]+\.vercel\.app", args.frontend)
            and re.fullmatch(r"https://[a-z0-9-]+\.hostless\.app", args.backend),
            "Use exact approved provider-generated HTTPS origins, with no path or trailing slash.")
    saved = None
    if args.after_restart:
        require(STATE.is_file(), "The first live smoke check has not saved an accepted run.")
        saved = json.loads(STATE.read_text(encoding="utf-8"))
        require(saved["frontend"] == args.frontend and saved["backend"] == args.backend,
                "The saved smoke check belongs to a different deployment.")

    policy = {"trust_env": False, "follow_redirects": False, "timeout": httpx.Timeout(135, connect=10)}
    with (httpx.Client(base_url=args.backend, **policy) as direct,
          httpx.Client(base_url=args.frontend, headers={"Origin": args.frontend, SESSION: "1"}, **policy) as owner,
          httpx.Client(base_url=args.frontend, headers={"Origin": args.frontend, SESSION: "1"}, **policy) as other):
        expect(direct.get("/health"), 200, "Direct Hostless liveness")
        expect(direct.get("/ready"), 200, "Direct Hostless readiness")
        expect(owner.get("/health"), 200, "Vercel health rewrite")
        owner_auth = authenticate(owner, create=args.live, label="Owner")
        other_auth = authenticate(other, create=args.live, label="Second")
        if saved is not None:
            check_document(owner, other, owner_auth, other_auth, saved["document_id"])
            response = owner.get(f"/api/conversations/{saved['conversation_id']}/messages", headers=owner_auth)
            expect(response, 200, "Conversation reload after restart")
            require(any("7319" in item["content"] for item in response.json()),
                    "The cited answer did not survive restart.")
            print("Restart checks passed for the private PDF, FAISS and conversation.")
            return

        content = synthetic_pdf(args.scanned_pages)
        started = monotonic()
        uploaded = owner.post(f"{DOCUMENTS}/upload", params={"filename": "synthetic-release.pdf"},
                              headers={**owner_auth, "Content-Type": "application/pdf"}, content=content)
        elapsed = monotonic() - started
        expect(uploaded, 201, "10 MiB PDF upload through Vercel")
        require(elapsed < 120, "PDF upload exceeded Vercel's external rewrite budget.")
        document = uploaded.json()
        ocr = sum(page["status"].startswith("recognized") for page in document["ocr_pages"])
        require(document["page_count"] == args.scanned_pages + 1 and ocr == args.scanned_pages,
                "Some scanned pages did not complete OCR.")
        print(f"10 MiB upload and OCR {elapsed:.2f}s, recognized {ocr}/{args.scanned_pages} scanned pages.")
        check_document(owner, other, owner_auth, other_auth, document["id"])
        answer = stream_answer(owner, owner_auth, document["id"])
        require("7319" in answer["answer"] and any(citation["document_id"] == document["id"]
                and 2 <= citation["page"] <= document["page_count"] and "7319" in citation["excerpt"]
                for citation in answer["citations"]), "The answer did not cite the correct scanned PDF evidence.")
        STATE.parent.mkdir(exist_ok=True)
        STATE.write_text(json.dumps({"frontend": args.frontend, "backend": args.backend,
                                     "document_id": document["id"], "conversation_id": answer["conversation_id"]}),
                         encoding="utf-8")
        print("Authentication, owner isolation, OCR, citations and streaming checks passed.")


if __name__ == "__main__":
    try:
        main()
    except httpx.HTTPError as error:
        raise SystemExit(f"The approved release request failed ({type(error).__name__}).") from None
