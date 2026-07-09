"""Request-size limits, enforced entirely in memory.

Three coordinated protections keep uploaded invoice bytes off disk and keep
memory use bounded, without ever surfacing a bare HTTP error to the caller
(the explanation IS the product -- even a too-large upload gets the same
explained result the /validate route would produce):

  * ``BodySizeCapMiddleware`` rejects a request body once it exceeds
    ``BODY_CAP``, counting bytes as the ASGI ``receive()`` channel delivers
    them -- *before* the multipart parser can accumulate more than that in
    memory.
  * ``MultiPartParser.spool_max_size`` is raised above ``BODY_CAP``. Starlette
    spools each uploaded file part into a ``SpooledTemporaryFile`` that rolls
    over to a real on-disk temp file once it exceeds ``spool_max_size``
    (Starlette's default is a mere 1 MiB). Since the middleware guarantees
    every body the app ever parses is <= ``BODY_CAP``, raising the spool
    threshold above ``BODY_CAP`` means that rollover can never be reached --
    invoice bytes stay in RAM for the lifetime of the request, matching the
    "never touch disk" privacy constraint.
  * ``Request._get_form`` is wrapped to raise ``max_part_size`` (a SEPARATE
    Starlette limit from ``spool_max_size`` above, default likewise 1 MiB)
    to ``BODY_CAP``. Unlike ``spool_max_size`` -- which only affects *when*
    a file part rolls over to disk -- ``max_part_size`` applies to every
    part, including non-file *fields*, and a part that exceeds it raises
    ``MultiPartException`` (surfaced by FastAPI as a bare 400) rather than
    an explained result. Browser form posts are multipart, so the
    /validate route's pasted-XML ``xml_text`` textarea is itself a
    non-file part; real XRechnung XML with base64-embedded attachments
    routinely exceeds 1 MiB. See ``_get_form_with_body_cap`` below for why
    this must be done by wrapping the method rather than mutating a class
    attribute.
"""

from __future__ import annotations

from typing import Any

from fastapi.exception_handlers import http_exception_handler as _default_http_exception_handler
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException
from starlette.formparsers import MultiPartParser
from starlette.requests import Request

from einvoice_core.explain import attach_explanations
from einvoice_core.models import Finding, InvoiceMeta, Severity, ValidationResult, Verdict
from einvoice_core.pipeline import DEFAULT_MAX_BYTES

# Multipart framing (boundary lines, per-part headers, field names) adds a
# little overhead on top of the raw invoice bytes that the /validate route
# itself caps at DEFAULT_MAX_BYTES. Give that framing room so a request at
# exactly the route's own limit is never rejected here first.
BODY_CAP = DEFAULT_MAX_BYTES + 256 * 1024

# Privacy constraint: uploaded bytes must never touch disk. BodySizeCapMiddleware
# guarantees request bodies are <= BODY_CAP, so a spool threshold comfortably
# above BODY_CAP is never reached -- rollover-to-disk becomes unreachable.
MultiPartParser.spool_max_size = BODY_CAP + 64 * 1024

# max_part_size can't be raised the same way spool_max_size was above: it is
# also a MultiPartParser class attribute (and FormParser's), but
# MultiPartParser.__init__ unconditionally does `self.max_part_size =
# max_part_size` from its own parameter (default 1024 * 1024), which shadows
# the class attribute on every instance regardless of what the class
# attribute is set to. And that parameter is never exposed by FastAPI: its
# request handler calls `await request.form()` bare (fastapi/routing.py),
# with no per-route or app-level knob to raise it. So the only place left to
# intervene is Starlette's own default -- `Request._get_form`, the sole
# caller of `MultiPartParser`/`FormParser`, which defaults `max_part_size` to
# 1 MiB and passes it straight through.
_original_get_form = Request._get_form


async def _get_form_with_body_cap(
    self: Request,
    *,
    max_files: int | float = 1000,
    max_fields: int | float = 1000,
    max_part_size: int = 1024 * 1024,
) -> Any:
    """Delegate to Starlette's real ``_get_form``, raising ``max_part_size``
    to ``BODY_CAP``.

    ``BodySizeCapMiddleware`` already bounds the *entire* request body at
    ``BODY_CAP``, so no single part can ever exceed ``BODY_CAP`` either --
    the 1 MiB default sub-limit is strictly tighter than that and adds
    nothing but a bare, unexplained 400 for legitimate multipart pastes/
    uploads between 1 MiB and ``BODY_CAP``. ``max()`` only ever widens the
    limit actually used, so an explicit caller that deliberately asked for
    something bigger than ``BODY_CAP`` still gets what it asked for.
    """
    return await _original_get_form(
        self,
        max_files=max_files,
        max_fields=max_fields,
        max_part_size=max(max_part_size, BODY_CAP),
    )


Request._get_form = _get_form_with_body_cap  # type: ignore[method-assign]


class BodyTooLarge(Exception):
    """Raised while receiving a request body that exceeds ``BODY_CAP``."""


class BodySizeCapMiddleware:
    """Pure-ASGI middleware that bounds request body size in memory.

    Design choice: a declared-Content-Length fast path was considered and
    dropped. Raising *before* ``self.app(...)`` is awaited would put the
    exception outside the layer FastAPI's exception-handling wraps, so it
    would surface as a generic 500 instead of the explained SIZE-LIMIT
    result -- the fast path would have to build and send its own ASGI
    response to behave correctly, which duplicates the handler's rendering.
    Simpler and sufficient: a single counting ``receive()`` wrapper. It
    raises the moment the running total crosses ``max_bytes``, from
    *inside* the call to ``self.app(...)``. Memory still stays bounded
    because the body is delivered (and handed to the multipart parser)
    incrementally as it is received, not buffered whole before parsing --
    so the cap holds even without the fast path.

    See ``body_too_large_handler`` below for a wiring subtlety this raise
    runs into: the ``BodyTooLarge`` it raises does not reach the app's
    exception middleware unmolested.
    """

    def __init__(self, app: Any, max_bytes: int = BODY_CAP) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        received = 0

        async def capped_receive() -> Any:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    raise BodyTooLarge()
            return message

        await self.app(scope, capped_receive, send)


def _size_limit_result(lang: str = "en") -> ValidationResult:
    """The same explained SIZE-LIMIT result the /validate route produces for
    an oversize body -- reused here so a body rejected before reaching the
    route gets an identical contract: HTTP 200 with an explanation, never a
    bare 413."""
    meta = InvoiceMeta(source_format="xml")
    finding = Finding(
        rule_id="SIZE-LIMIT",
        severity=Severity.FATAL,
        message=f"Input exceeds the {DEFAULT_MAX_BYTES} byte limit.",
    )
    findings = attach_explanations([finding], lang)
    return ValidationResult(verdict=Verdict.ERROR, meta=meta, findings=tuple(findings))


async def body_too_large_handler(request: Request, exc: Exception) -> Any:
    """Renders the explained SIZE-LIMIT result for a body rejected by
    BodySizeCapMiddleware -- HTTP 200, never a bare error status.

    WIRING SUBTLETY, confirmed empirically (not the originally assumed
    shape): ``/validate`` always parses its body via ``await
    request.form()`` (every field is a ``Form(...)``/``UploadFile``
    parameter). FastAPI's own request handler
    (``fastapi.routing.get_request_handler``) wraps that call in a blanket
    ``except Exception as e: raise HTTPException(400, "There was an error
    parsing the body") from e``. That catches our ``BodyTooLarge`` *before*
    it can ever propagate to Starlette's ``ExceptionMiddleware`` as
    ``BodyTooLarge`` -- and FastAPI additionally installs a default handler
    for ``HTTPException`` at the app level, so by the time control would
    return to this middleware layer, ExceptionMiddleware has already
    resolved the substituted ``HTTPException`` via that default handler and
    sent a bare "400 There was an error parsing the body" response. A
    handler registered only for ``BodyTooLarge`` is therefore never invoked
    in practice for this route.

    The fix: also register this same handler for ``HTTPException`` (which
    overrides FastAPI's default for the whole app), and recognize our case
    by its chained cause -- ``raise ... from e`` sets ``exc.__cause__`` to
    the original ``BodyTooLarge``. Any other ``HTTPException`` (e.g. a
    genuine 404, or a truly malformed multipart body from a broken client)
    is passed through to FastAPI's normal default handler unchanged.
    """
    if not isinstance(exc, BodyTooLarge) and not isinstance(exc.__cause__, BodyTooLarge):
        return await _default_http_exception_handler(request, exc)  # type: ignore[arg-type]

    # Imported lazily (mirrors web.main's lazy `from web.routes import router`)
    # to avoid making module import order matter, and because the body was
    # rejected before form parsing, so there's no parsed `lang` to honor here
    # (lang stays hardcoded "en" -- documented deferred minor). Rendering via
    # the shared `_render` helper (rather than calling `templates.TemplateResponse`
    # directly, as before Task 12) is what supplies the `t`/hreflang-path
    # context the i18n-ed templates now require; it also sets the `lang`
    # cookie on this path, which is harmless (same "language preference
    # only" cookie every other page sets) and keeps this handler from having
    # to duplicate _render's context-building by hand.
    from web.routes import _render, _to_json, _wants_json

    result = _size_limit_result()
    if _wants_json(request):
        return JSONResponse(_to_json(result))
    return _render(request, "index.html", "en", result=result)
