from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from einvoice_core.explain import load_explanations
from einvoice_core.rules_registry import load_manifest
from einvoice_core.schematron import get_runner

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
    app.mount("/static", StaticFiles(directory=str(_STATIC)), name="static")
    app.include_router(router)
    return app


app = create_app()
