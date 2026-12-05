.PHONY: install build test lint dev-api dev-web

install:
	uv sync
	cd web && npm install

build:            ## build the reader UI into the Python package
	cd web && npm run build

test:
	uv run pytest -q
	cd web && npm run typecheck && npm test

lint:
	uv run ruff check src tests
	uv run ruff format --check src tests

dev-api:          ## backend with fake translator; BOOK=path/to.pdf
	uv run scholarflow open "$(BOOK)" --backend fake --no-browser

dev-web:          ## frontend with hot reload, proxies /api to dev-api
	cd web && npm run dev

# --- benchmark (see benchmark/README.md) ---
.PHONY: bench-extract bench-sample bench-export bench-review bench-stats
bench-extract:    ## clone D2L at the pinned commit, extract all units
	test -d benchmark/.cache/d2l-en || git clone -q https://github.com/d2l-ai/d2l-en.git benchmark/.cache/d2l-en
	git -C benchmark/.cache/d2l-en checkout -q 23d7a5aecceee57d1292c56e90cce307f183bb0a
	uv run python -m scholarflow.bench extract
bench-sample:
	uv run python -m scholarflow.bench sample
bench-export:
	uv run python -m scholarflow.bench export
bench-review:
	uv run python -m scholarflow.bench review
bench-stats:
	uv run python -m scholarflow.bench stats
