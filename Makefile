.PHONY: lint test deploy-dev deploy-staging deploy-prod sync-metadata docker

# --- Development ---
lint:
	ruff check src/ tests/
	ruff format --check src/ tests/
	cfn-lint infra/template.yaml

format:
	ruff format src/ tests/

test:
	pytest tests/unit/ -v --cov=src --cov-report=term-missing

test-integration:
	pytest tests/integration/ -v --timeout=120

# --- Deployment ---
deploy-dev:
	aws cloudformation deploy \
		--template-file infra/template.yaml \
		--stack-name text-to-sql-agent-dev \
		--parameter-overrides file://infra/parameters/dev.json \
		--capabilities CAPABILITY_NAMED_IAM \
		--no-fail-on-empty-changeset

deploy-staging:
	aws cloudformation deploy \
		--template-file infra/template.yaml \
		--stack-name text-to-sql-agent-staging \
		--parameter-overrides file://infra/parameters/staging.json \
		--capabilities CAPABILITY_NAMED_IAM \
		--no-fail-on-empty-changeset

deploy-prod:
	aws cloudformation deploy \
		--template-file infra/template.yaml \
		--stack-name text-to-sql-agent-prod \
		--parameter-overrides file://infra/parameters/prod.json \
		--capabilities CAPABILITY_NAMED_IAM \
		--no-fail-on-empty-changeset

# --- Metadata ---
sync-metadata:
	./scripts/sync_metadata.sh $(ENV)

# --- Docker ---
docker:
	docker build -t text-to-sql-agent .

docker-run:
	docker run --env-file .env text-to-sql-agent

# --- Utilities ---
warm-cache:
	python scripts/warm_cache.py

benchmark:
	python scripts/benchmark.py
