# Copy .env.example to .env before running Docker targets.

.DEFAULT_GOAL := help
.PHONY: help up down logs test lint format ps

help:
	@echo Available targets:
	@echo   up      - Build and start all services in detached mode
	@echo   down    - Stop and remove containers
	@echo   logs    - Follow logs from all services
	@echo   ps      - Show service status
	@echo   test    - Run pytest suite
	@echo   lint    - Run ruff lint and format checks
	@echo   format  - Auto-format and apply safe lint fixes with ruff

up:
	docker compose up -d --build

down:
	docker compose down

logs:
	docker compose logs -f --tail=100

ps:
	docker compose ps

test:
	python -m pytest

lint:
	ruff check .
	ruff format --check .

format:
	ruff format .
	ruff check --fix .
