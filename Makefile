.PHONY: up down test assess secret-scan

up:
	docker compose up --build

down:
	docker compose down -v

test:
	PYTHONPATH=backend python -m pytest backend/tests -v

assess:
	PYTHONPATH=backend python -m scripts.run_task --task all --save-traces traces

secret-scan:
	python backend/scripts/secret_scan.py .
