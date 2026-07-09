from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException

from einvoice_core.explain import load_explanations
from einvoice_core.rules_registry import load_manifest
from einvoice_core.schematron import get_runner
from web.limits import BODY_CAP, BodySizeCapMiddleware, BodyTooLarge, body_too_large_handler

_STATIC = Path(__file__).parent / "static"

_WARMUP_XML = b'<Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"/>'


@asynccontextmanager
async def _lifespan(app: FastAPI):
    load_explanations()
    res = load_manifest()["ubl-invoice"]
    runner = get_runner()
    for xslt in (res.en16931, res.xrechnung):
        runner.run(_WARMUP_XML, xslt)
    yield


def create_app() -> FastAPI:
    from web.routes import router

    app = FastAPI(title="XRechnung & ZUGFeRD Validator", lifespan=_lifespan)
    # Bound request body size in memory before it ever reaches the parser
    # (Finding 1); the explanation for a rejected body is rendered by
    # body_too_large_handler, never a bare 413. Registered for both
    # BodyTooLarge (direct propagation) and HTTPException (the shape
    # FastAPI's own request-parsing code substitutes it with for this form
    # -parsing route -- see body_too_large_handler's docstring).
    app.add_middleware(BodySizeCapMiddleware, max_bytes=BODY_CAP)
    app.add_exception_handler(BodyTooLarge, body_too_large_handler)
    app.add_exception_handler(HTTPException, body_too_large_handler)
    app.mount("/static", StaticFiles(directory=str(_STATIC)), name="static")
    app.include_router(router)
    return app


app = create_app()
