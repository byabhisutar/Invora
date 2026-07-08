import threading
from pathlib import Path

from saxonche import PySaxonProcessor


class SchematronRunner:
    """Runs official compiled Schematron-XSLTs. One Saxon processor per
    process; compiled stylesheets cached per path. Saxon usage is serialized
    with a lock — SaxonC-HE contexts are not guaranteed thread-safe."""

    def __init__(self) -> None:
        self._proc = PySaxonProcessor(license=False)
        self._xslt = self._proc.new_xslt30_processor()
        self._compiled: dict[str, object] = {}
        self._lock = threading.Lock()

    def run(self, xml: bytes, xslt_path: Path) -> str:
        key = str(xslt_path)
        with self._lock:
            if key not in self._compiled:
                self._compiled[key] = self._xslt.compile_stylesheet(stylesheet_file=key)
            node = self._proc.parse_xml(xml_text=xml.decode("utf-8"))
            result = self._compiled[key].transform_to_string(xdm_node=node)
        if result is None:
            raise RuntimeError(f"Saxon transform produced no output for {xslt_path.name}")
        return result


_runner: SchematronRunner | None = None
_runner_lock = threading.Lock()


def get_runner() -> SchematronRunner:
    global _runner
    with _runner_lock:
        if _runner is None:
            _runner = SchematronRunner()
        return _runner
