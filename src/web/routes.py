from dataclasses import asdict
from pathlib import Path

from fastapi import APIRouter, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates

from einvoice_core.models import ValidationResult
from einvoice_core.pipeline import DEFAULT_MAX_BYTES, validate

router = APIRouter()
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))


def _wants_json(request: Request) -> bool:
    return "application/json" in request.headers.get("accept", "").lower()


def _to_json(result: ValidationResult) -> dict:
    return {
        "verdict": result.verdict.value,
        "meta": asdict(result.meta),
        "counts": {"fatal": result.fatal_count, "warning": result.warning_count},
        "findings": [asdict(f) for f in result.findings],
    }


@router.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse(request, "index.html", {"lang": "en", "result": None})


@router.post("/validate")
async def do_validate(
    request: Request,
    xml_text: str = Form(""),
    file: UploadFile | None = None,
    lang: str = Form("en"),
    xrechnung: str = Form("auto"),
):
    # Real browsers submit an empty `file` part even when the user only
    # pasted XML into the textarea. Read the upload if present, but fall
    # back to the pasted text only when the upload carried no bytes at all.
    # RFC 7578 permits filename="" on a part that still has real content, so
    # keying the fallback on filename (rather than on the bytes themselves)
    # would silently discard a genuine, merely unnamed, upload.
    data = await file.read() if file is not None else b""
    if not data:
        data = xml_text.encode("utf-8")
    layer = {"on": True, "off": False}.get(xrechnung)  # "auto" -> None
    result = validate(data, lang=lang, xrechnung=layer, max_bytes=DEFAULT_MAX_BYTES)
    if _wants_json(request):
        return JSONResponse(_to_json(result))
    return templates.TemplateResponse(request, "index.html", {"lang": lang, "result": result})
