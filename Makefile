.PHONY: install run test test-cov lint security load-test migrate up down

install:
	python -m pip install -e '.[dev]'
run:
	uvicorn app.main:app --reload
test:
	pytest -q
test-cov:
	pytest --cov=app --cov-branch --cov-report=term-missing --cov-fail-under=85
lint:
	ruff check .
security:
	bandit -q -r app -ll
	pip-audit
load-test:
	locust -f performance/locustfile.py --headless -u 20 -r 5 -t 60s --host http://127.0.0.1:8000
migrate:
	alembic upgrade head
up:
	docker compose up -d --build
down:
	docker compose down

