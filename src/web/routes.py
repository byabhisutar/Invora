from dataclasses import asdict
from pathlib import Path

from fastapi import APIRouter, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

import web.waitlist as waitlist
from einvoice_core.models import ValidationResult
from einvoice_core.pipeline import DEFAULT_MAX_BYTES, validate
from web.i18n import SUPPORTED, translate

router = APIRouter()
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))

# Page slug -> (english path, german path). Keyed by a page slug (always a
# code-controlled literal passed by the route handlers below, never derived
# from user input) rather than the template name, so multiple templates can
# share language-toggle geometry if the site grows more pages.
_PAGE_PATHS = {
    "index": ("/", "/de/"),
    "privacy": ("/privacy", "/de/privacy"),
    "imprint": ("/imprint", "/de/imprint"),
}


def _wants_json(request: Request) -> bool:
    return "application/json" in request.headers.get("accept", "").lower()


def _to_json(result: ValidationResult) -> dict:
    return {
        "verdict": result.verdict.value,
        "meta": asdict(result.meta),
        "counts": {"fatal": result.fatal_count, "warning": result.warning_count},
        "findings": [asdict(f) for f in result.findings],
    }


def _render(
    request: Request,
    template: str,
    lang: str,
    page: str = "index",
    status_code: int = 200,
    **ctx,
):
    # `.get(..., _PAGE_PATHS["index"])` rather than `_PAGE_PATHS[page]`: page
    # is always one of the literals above in this codebase, but the lookup
    # must never KeyError even if that ever stops being true.
    en_path, de_path = _PAGE_PATHS.get(page, _PAGE_PATHS["index"])
    resp = templates.TemplateResponse(
        request,
        template,
        {
            "lang": lang,
            "t": lambda key: translate(lang, key),
            "en_path": en_path,
            "de_path": de_path,
            "alt_path": de_path if lang == "en" else en_path,
            **ctx,
        },
        status_code=status_code,
    )
    resp.set_cookie("lang", lang, samesite="lax")
    return resp


@router.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return _render(request, "index.html", "en", result=None)


@router.get("/de/", response_class=HTMLResponse)
async def index_de(request: Request):
    return _render(request, "index.html", "de", result=None)


@router.get("/privacy", response_class=HTMLResponse)
async def privacy(request: Request):
    return _render(request, "privacy.html", "en", page="privacy")


@router.get("/de/privacy", response_class=HTMLResponse)
async def privacy_de(request: Request):
    return _render(request, "privacy.html", "de", page="privacy")


@router.get("/imprint", response_class=HTMLResponse)
async def imprint(request: Request):
    return _render(request, "imprint.html", "en", page="imprint")


@router.get("/de/imprint", response_class=HTMLResponse)
async def imprint_de(request: Request):
    return _render(request, "imprint.html", "de", page="imprint")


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
    # `lang` is a user-controlled form field. The pipeline's own explanation
    # lookup already falls back to English internally for an unsupported
    # value, so it is passed through unchanged below -- but the page chrome
    # (lang attribute, cookie, t() lookups) must not echo an arbitrary value
    # back verbatim, so it gets its own validated copy.
    render_lang = lang if lang in SUPPORTED else "en"
    result = validate(data, lang=lang, xrechnung=layer, max_bytes=DEFAULT_MAX_BYTES)
    if _wants_json(request):
        return JSONResponse(_to_json(result))
    return _render(request, "index.html", render_lang, result=result)


@router.post("/waitlist")
async def join_waitlist(
    request: Request,
    email: str = Form(...),
    consent: str = Form(""),
    lang: str = Form("en"),
    source: str = Form("footer"),
):
    # `lang` is user-controlled; the redirect target below must never be
    # derived from the raw value (open-redirect guard) -- only these two
    # literal targets are ever valid, and the sanitized copy is also what
    # gets rendered/stored, never the raw one.
    render_lang = lang if lang in SUPPORTED else "en"
    if consent != "on":
        return _render(
            request, "index.html", render_lang, result=None,
            waitlist_error=translate(render_lang, "waitlist.consent_required"),
            status_code=422,
        )
    try:
        # Read `waitlist.DB_PATH` here (module attribute, at call time) rather
        # than capturing it as a default argument, so tests can monkeypatch
        # it per-test.
        waitlist.add_signup(waitlist.DB_PATH, email, locale=render_lang, source=source)
    except ValueError:
        return _render(
            request, "index.html", render_lang, result=None,
            waitlist_error=translate(render_lang, "waitlist.bad_email"),
            status_code=422,
        )
    home = "/de/" if render_lang == "de" else "/"
    return RedirectResponse(url=f"{home}?joined=1", status_code=303)
