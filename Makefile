.DEFAULT_GOAL := help
BACKEND := backend
WEBAPP := webapp
UV := cd $(BACKEND) && uv run

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

install: ## Install backend and webapp dependencies
	cd $(BACKEND) && uv sync --frozen
	@if [ -f $(WEBAPP)/package.json ]; then cd $(WEBAPP) && npm ci; fi

lint: ## Ruff (lint + format check) and ESLint
	$(UV) ruff check .
	$(UV) ruff format --check .
	@if [ -f $(WEBAPP)/package.json ]; then cd $(WEBAPP) && npm run lint; fi

format: ## Auto-format the code
	$(UV) ruff check --fix .
	$(UV) ruff format .
	@if [ -f $(WEBAPP)/package.json ]; then cd $(WEBAPP) && npm run format; fi

typecheck: ## mypy (strict) and tsc
	$(UV) mypy
	@if [ -f $(WEBAPP)/package.json ]; then cd $(WEBAPP) && npm run typecheck; fi

test: ## Run all tests with coverage
	$(UV) pytest --cov --cov-report=term
	@if [ -f $(WEBAPP)/package.json ]; then cd $(WEBAPP) && npm test; fi

check: lint typecheck test ## Everything CI runs

migrate: ## Apply database migrations
	$(UV) alembic upgrade head

migration: ## Create a migration: make migration m="add foo"
	$(UV) alembic revision --autogenerate -m "$(m)"

seed: ## Seed the starter catalog plus fake stock for development (idempotent)
	$(UV) pro-service seed --demo-stock

bot: ## Run the bot (polling in development)
	$(UV) python -m pro_service.bot

api: ## Run the API with autoreload
	$(UV) uvicorn pro_service.api.app:create_app --factory --reload --host 127.0.0.1 --port 8030

backup: ## Dump the database now (pg_dump with rotation)
	$(UV) pro-service backup

deploy: ## Update a running installation: make deploy docroot=... user=...
	deploy/deploy.sh $(docroot) $(user)

webapp: ## Run the Mini App dev server
	cd $(WEBAPP) && npm run dev

build: ## Build the Mini App
	cd $(WEBAPP) && npm run build

publish: ## Build and publish the Mini App: make publish docroot=/home/<domain>/public_html user=<site-user>
	deploy/publish-webapp.sh "$(docroot)" "$(user)"

.PHONY: help install lint format typecheck test check migrate migration seed bot api backup deploy webapp build publish
