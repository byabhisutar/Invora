.PHONY: test conformance run

test:
	uv run pytest

conformance:
	uv run pytest -m conformance

run:
	uv run uvicorn web.main:app --reload --port 8000
