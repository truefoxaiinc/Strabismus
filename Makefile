.PHONY: install run test lint migrate up down

install:
	python -m pip install -e '.[dev]'
run:
	uvicorn app.main:app --reload
test:
	pytest -q
lint:
	ruff check .
migrate:
	alembic upgrade head
up:
	docker compose up -d --build
down:
	docker compose down

