COMPOSE ?= docker compose

.PHONY: up down restart logs ps build migrate revision test test-backend test-frontend

up:
	$(COMPOSE) up --build -d

down:
	$(COMPOSE) down

restart:
	$(COMPOSE) restart api

logs:
	$(COMPOSE) logs -f api web

ps:
	$(COMPOSE) ps

build:
	$(COMPOSE) build

migrate:
	$(COMPOSE) exec api alembic upgrade head

revision:
	$(COMPOSE) exec api alembic revision --autogenerate -m "$(m)"

test-backend:
	$(COMPOSE) exec api pytest -q

test-frontend:
	$(COMPOSE) exec web npm run build

test: test-backend test-frontend
