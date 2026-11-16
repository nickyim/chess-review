# Chess Review dev commands. Run `make help` for the list.

VENV    := .venv
PY      := $(abspath $(VENV))/bin/python
ALEMBIC := $(abspath $(VENV))/bin/alembic
UVICORN := $(abspath $(VENV))/bin/uvicorn

.DEFAULT_GOAL := help
.PHONY: help install db db-wait migrate db-reset db-shell dev api worker web test backup

help: ## Show this help
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-10s %s\n", $$1, $$2}'

install: ## Install backend and frontend dependencies
	test -d $(VENV) || python3 -m venv $(VENV)
	$(PY) -m pip install -r backend/requirements.txt -r backend/requirements-dev.txt
	cd frontend && npm install

db: ## Start the local Postgres container
	docker compose up -d db
	@$(MAKE) --no-print-directory db-wait

db-wait:
	@echo "Waiting for Postgres..."
	@until docker compose exec -T db pg_isready -U chess -d chess_review >/dev/null 2>&1; do sleep 1; done

migrate: db ## Apply database migrations
	cd backend && $(ALEMBIC) upgrade head

db-reset: ## Wipe the local database and rebuild it from migrations
	docker compose down -v
	@$(MAKE) --no-print-directory migrate

db-shell: db ## Open psql on the local database
	docker compose exec db psql -U chess -d chess_review

dev: migrate ## Start database, API (:8000), analysis worker and frontend (:3000); Ctrl-C stops all
	@trap 'kill 0' INT TERM; \
	(cd backend && $(UVICORN) main:app --reload --host 127.0.0.1 --port 8000) & \
	(cd backend && $(PY) -m worker) & \
	(cd frontend && npm run dev) & \
	wait

api: migrate ## Start only the API
	cd backend && $(UVICORN) main:app --reload --host 127.0.0.1 --port 8000

worker: migrate ## Start only an analysis worker (run several for more throughput)
	cd backend && $(PY) -m worker

web: ## Start only the frontend
	cd frontend && npm run dev

TEST_DATABASE_URL := postgresql://chess:chess@localhost:5433/chess_review_test

test: db ## Run backend tests (against a separate chess_review_test DB)
	@docker compose exec -T db psql -U chess -d postgres -Atc \
		"select 1 from pg_database where datname='chess_review_test'" | grep -q 1 \
		|| docker compose exec -T db createdb -U chess chess_review_test
	cd backend && DATABASE_URL=$(TEST_DATABASE_URL) $(ALEMBIC) upgrade head
	cd backend && TEST_DATABASE_URL=$(TEST_DATABASE_URL) $(PY) -m pytest -q

backup: ## Dump the local database to backups/<timestamp>.sql
	@mkdir -p backups
	docker compose exec -T db pg_dump -U chess chess_review > backups/chess_review_$$(date +%Y%m%d_%H%M%S).sql
	@echo "Saved to backups/"
