COMPOSE ?= docker compose

.PHONY: up down restart logs ps build migrate revision test test-backend test-frontend lint coverage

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

lint:
	$(COMPOSE) exec -T api ruff check app tests
	$(COMPOSE) exec -T web npm run lint
	$(COMPOSE) exec -T web npm run format:check

test-backend:
	$(COMPOSE) exec -T api pytest -q

test-frontend:
	$(COMPOSE) exec -T web npm run lint
	$(COMPOSE) exec -T web npm run format:check
	$(COMPOSE) exec -T web npm run test
	$(COMPOSE) exec -T web npm run build

coverage:
	$(COMPOSE) exec -T api pytest -q --cov=app --cov-report=term-missing
	$(COMPOSE) exec -T web npm run test:coverage

test: test-backend test-frontend
