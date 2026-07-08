"""Smoke test: SaxonC-HE must compile and run an XSLT 2.0 stylesheet."""
from saxonche import PySaxonProcessor

XSLT = """<xsl:stylesheet version="2.0"
    xmlns:xsl="http://www.w3.org/1999/XSL/Transform">
  <xsl:template match="/">
    <out><xsl:value-of select="upper-case(/doc/msg)"/></out>
  </xsl:template>
</xsl:stylesheet>"""


def test_saxon_runs_xslt2():
    with PySaxonProcessor(license=False) as proc:
        xslt_proc = proc.new_xslt30_processor()
        exe = xslt_proc.compile_stylesheet(stylesheet_text=XSLT)
        node = proc.parse_xml(xml_text="<doc><msg>hello</msg></doc>")
        result = exe.transform_to_string(xdm_node=node)
        assert "HELLO" in result
