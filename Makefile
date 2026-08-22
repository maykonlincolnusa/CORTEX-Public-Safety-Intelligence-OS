.PHONY: up down logs test frontend-build

up:
	docker compose up --build

down:
	docker compose down

logs:
	docker compose logs -f

test:
	cd services/api-gateway && .\.venv\Scripts\python.exe -m pytest

frontend-build:
	cd apps/operator-console && npm run build
