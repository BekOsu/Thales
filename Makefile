.PHONY: up down build logs ps test clean shell-db shell-redis shell-questdb dev-frontend

up:
	docker compose up -d

down:
	docker compose down

build:
	docker compose build

logs:
	docker compose logs -f

ps:
	docker compose ps

test:
	cd orchestrator && go test ./...
	cd arbitrage-scanner && go test ./...
	cd market-data && go test ./...
	cd trend-engine && python -m pytest tests/ -v
	cd ai-agents && python -m pytest tests/ -v

dev-frontend:
	cd frontend && npm install && npm run dev

clean:
	docker compose down -v
	find . -name "__pycache__" -type d -exec rm -rf {} + 2>/dev/null || true
	find . -name "*.pyc" -delete 2>/dev/null || true

shell-db:
	docker compose exec timescaledb psql -U thales -d thales

shell-redis:
	docker compose exec redis redis-cli

shell-questdb:
	docker compose exec questdb /bin/bash
