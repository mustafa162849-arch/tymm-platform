.PHONY: check test
check:
	ruff check . && mypy src && pytest -q
test:
	pytest -q
