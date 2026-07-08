import io

import pikepdf

KNOWN_ATTACHMENT_NAMES: tuple[str, ...] = (
    "factur-x.xml", "zugferd-invoice.xml", "xrechnung.xml",
)


class PdfExtractionError(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def extract_xml(pdf: bytes) -> tuple[bytes, str]:
    try:
        doc = pikepdf.open(io.BytesIO(pdf))
    except pikepdf.PasswordError as e:
        raise PdfExtractionError("PDF-ENCRYPTED") from e
    except pikepdf.PdfError as e:
        raise PdfExtractionError("PDF-CORRUPT") from e
    with doc:
        for name, spec in doc.attachments.items():
            if name.lower() in KNOWN_ATTACHMENT_NAMES:
                return spec.get_file().read_bytes(), name
    raise PdfExtractionError("PDF-NO-XML")


def detect_zugferd_profile(guideline_id: str | None) -> str:
    if not guideline_id:
        return "UNKNOWN"
    g = guideline_id.lower()
    if "minimum" in g:
        return "MINIMUM"
    if "basicwl" in g:
        return "BASIC-WL"
    if "xrechnung" in g:
        return "XRECHNUNG"
    if "extended" in g:
        return "EXTENDED"
    if "basic" in g:
        return "BASIC"
    if g.startswith("urn:cen.eu:en16931:2017"):
        return "EN16931"
    return "UNKNOWN"
