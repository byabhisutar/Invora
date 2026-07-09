.PHONY: test conformance run docker

test:
	uv run pytest

conformance:
	uv run pytest -m conformance

run:
	uv run uvicorn web.main:app --reload --port 8000

docker:
	docker build -f deploy/Dockerfile -t einvoice-validator .
	docker run --rm -p 8000:8000 einvoice-validator
