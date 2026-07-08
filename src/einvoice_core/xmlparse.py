from lxml import etree


class XMLParseError(Exception):
    def __init__(self, message: str, line: int | None = None, column: int | None = None):
        super().__init__(message)
        self.line = line
        self.column = column


# Reject DTDs: the validator processes untrusted uploads, and rejecting
# <!DOCTYPE outright closes XXE and entity-expansion attacks. Real e-invoices
# never carry a DTD.
#
# Detection happens after parsing, via root.getroottree().docinfo.doctype,
# rather than by scanning the raw bytes for a literal "<!DOCTYPE" marker.
# A pre-parse byte scan is not encoding-proof (e.g. a UTF-16-encoded document
# contains no contiguous ASCII "<!DOCTYPE" bytes) and can false-positive on
# the literal text "<!DOCTYPE" appearing inside a comment, CDATA section, or
# other text content. Post-parse docinfo detection sidesteps both problems.
# The parser flags below (resolve_entities=False, load_dtd=False, etc.)
# independently guarantee that no entity is ever resolved during the parse
# itself, regardless of whether a DOCTYPE is present.
_PARSER = etree.XMLParser(
    resolve_entities=False,
    no_network=True,
    load_dtd=False,
    dtd_validation=False,
    huge_tree=False,
)


def safe_parse(data: bytes) -> etree._Element:
    try:
        root = etree.fromstring(data, parser=_PARSER)
    except etree.XMLSyntaxError as e:
        line, column = (e.position or (None, None))
        raise XMLParseError(str(e), line=line, column=column) from e
    if root.getroottree().docinfo.doctype:
        raise XMLParseError("Input contains a DTD (DOCTYPE), which is not allowed.")
    return root
