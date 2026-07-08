from lxml import etree


class XMLParseError(Exception):
    def __init__(self, message: str, line: int | None = None, column: int | None = None):
        super().__init__(message)
        self.line = line
        self.column = column


# Reject DTDs before parsing: the validator processes untrusted uploads, and
# rejecting <!DOCTYPE outright closes XXE and entity-expansion attacks. Real
# e-invoices never carry a DTD.
_DOCTYPE_MARKER = b"<!DOCTYPE"

_PARSER = etree.XMLParser(
    resolve_entities=False,
    no_network=True,
    load_dtd=False,
    dtd_validation=False,
    huge_tree=False,
)


def safe_parse(data: bytes) -> etree._Element:
    if _DOCTYPE_MARKER in data[:4096] or _DOCTYPE_MARKER in data:
        raise XMLParseError("Input contains a DTD (DOCTYPE), which is not allowed.")
    try:
        return etree.fromstring(data, parser=_PARSER)
    except etree.XMLSyntaxError as e:
        line, column = (e.position or (None, None))
        raise XMLParseError(str(e), line=line, column=column) from e
