.PHONY: help install lint test run migrate docker-up docker-down

help:
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-15s\033[0m %s\n", $$1, $$2}'

install:
	pip install -r requirements.txt
	pip install -e ".[dev]"

lint:
	ruff check app tests
	ruff format --check app tests

test:
	python -m pytest tests/ -v

run:
	uvicorn app.main:app --reload

migrate:
	alembic upgrade head

docker-up:
	docker compose up --build -d

docker-down:
	docker compose down
