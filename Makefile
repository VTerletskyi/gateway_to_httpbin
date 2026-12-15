POETRY ?= poetry

.PHONY: install up down logs run test coverage lint lint-fix fmt fix verify

install:
	$(POETRY) install --with dev

up:
	docker compose up --build

down:
	docker compose down

logs:
	docker compose logs -f gateway

# Local process against any httpbin: set UPSTREAM__BASE_URL in .env (see .env.example).
run:
	$(POETRY) run web

test:
	$(POETRY) run pytest

coverage:
	$(POETRY) run pytest --cov=httpbin_gateway --cov-branch --cov-report=term-missing

lint:
	$(POETRY) run ruff check . && $(POETRY) run ruff format --check .

lint-fix:
	$(POETRY) run ruff check --fix .

fmt:
	$(POETRY) run ruff format .

fix:
	$(POETRY) run ruff check --fix . && $(POETRY) run ruff format .

verify: lint test
