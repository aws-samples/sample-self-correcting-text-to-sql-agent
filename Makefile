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
# Deploys via scripts/deploy.py, which is cross-platform (macOS/Linux/Windows) and needs
# only Python 3.8+ and the AWS CLI (no `jq`). It converts the parameter JSON into the
# `Key=Value` overrides that `aws cloudformation deploy` expects.
#
# On Windows without `make`, run the script directly, e.g.:
#   python scripts/deploy.py --env dev --profile myprofile --region us-east-1
#
# Optional pass-through vars:  make deploy-dev AWS_PROFILE=myprofile AWS_REGION=us-east-1
PYTHON      ?= python
PROFILE_ARG = $(if $(AWS_PROFILE),--profile $(AWS_PROFILE),)
REGION_ARG  = $(if $(AWS_REGION),--region $(AWS_REGION),)

deploy-dev:
	$(PYTHON) scripts/deploy.py --env dev $(PROFILE_ARG) $(REGION_ARG)

deploy-staging:
	$(PYTHON) scripts/deploy.py --env staging $(PROFILE_ARG) $(REGION_ARG)

deploy-prod:
	$(PYTHON) scripts/deploy.py --env prod $(PROFILE_ARG) $(REGION_ARG)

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
