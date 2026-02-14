.PHONY: image start-backend start-dev-backend stop restart help api-test load-test load-test-full

# Default target
help:
	@echo "Targets:"
	@echo "  make image             - Build Docker image for the app"
	@echo "  make start-dev-backend - Start backend in foreground (DB + app + workers, logs in terminal)"
	@echo "  make start-backend     - Start backend detached (DB + app + workers)"
	@echo "  make stop              - Stop and remove backend containers"
	@echo "  make restart           - Stop, remove, then start (fresh containers, fresh logs)"
	@echo "  make api-test          - Run API tests against running platform (API_BASE_URL, default localhost:8000)"

# Build the app Docker image
image:
	docker compose build

# Start backend in foreground (dev: see logs)
start-dev-backend:
	docker compose up

# Start backend detached: PostgreSQL + FastAPI app + workers
start-backend:
	docker compose up -d

# Stop backend containers
stop:
	docker compose down

# Restart: remove containers then start (new containers = fresh logs)
restart: stop
	docker compose up -d

# API tests against running platform (start backend first: make start-dev-backend or make start-backend)
api-test:
	pytest tests/platform/ -v -m platform

# Load test: 1k/3k RPS search, 100/300 RPS booking; p90 <= 100ms (search), <= 300ms (booking)
# Start backend first. Set LOAD_TEST_HOST if needed (default http://localhost:8000).
# Quick: make load-test (single 60s phase). Full 2-phase + p90 assert: make load-test-full
load-test:
	pipenv run locust -f locustfile.py --host=$${LOAD_TEST_HOST:-http://localhost:8000} --headless \
	  -u 1100 -r 200 --run-time 60s --csv load_test --html load_test_report.html

load-test-full:
	pipenv run python scripts/load_test_run.py
