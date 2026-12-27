"""Optional local FastAPI adapter. No LLM/network calls; no file persistence."""

from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse

from .agent import analyze
from .data import InputError, MAX_BYTES, MAX_SCHEMA_BYTES, parse_csv, parse_schema

app = FastAPI(title="Data Quality Analyst", version="1.0.0",
              description="Local read-only CSV audit; see /docs for the upload form.")

MAX_REQUEST_BYTES = MAX_BYTES + MAX_SCHEMA_BYTES + 100_000  # multipart overhead


class LimitAnalyzeBody:
    """Bound total request bytes before processing multipart files."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"] != "/analyze" or scope["method"] != "POST":
            await self.app(scope, receive, send)
            return
        too_large = JSONResponse({"detail": "Upload request is too large."}, status_code=413)
        for name, value in scope.get("headers", []):
            if name.lower() == b"content-length":
                try:
                    if int(value) > MAX_REQUEST_BYTES:
                        await too_large(scope, receive, send)
                        return
                except ValueError:
                    await JSONResponse({"detail": "Invalid content length."}, status_code=400)(scope, receive, send)
                    return
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            payload = message.get("body", b"")
            if len(body) + len(payload) > MAX_REQUEST_BYTES:
                await too_large(scope, receive, send)
                return
            body.extend(payload)
            if not message.get("more_body", False):
                break

        first = True
        async def replay():
            nonlocal first
            if first:
                first = False
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()

        await self.app(scope, replay, send)


app.add_middleware(LimitAnalyzeBody)



@app.get("/", response_class=HTMLResponse)
def home():
    return Path(__file__).with_name("ui.html").read_text(encoding="utf-8")


@app.get("/health")
def health():
    return {"status": "ok", "planner": "local", "read_only": True}


@app.post("/analyze")
def analyze_upload(csv_file: UploadFile = File(...), contract_json: str | None = Form(None)):
    try:
        dataset = parse_csv(csv_file.file.read(MAX_BYTES + 1))
        schema = parse_schema(contract_json.encode("utf-8")) if contract_json else None
        return analyze(dataset, schema)
    except (InputError, UnicodeError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    finally:
        csv_file.file.close()
