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
# NOTE: `aws cloudformation deploy` does NOT accept `--parameter-overrides file://...`
# (that syntax is only for `create-stack`/`update-stack`). The parameter files use the
# {"Parameters":[{"ParameterKey","ParameterValue"}]} shape, so we convert them to the
# `Key=Value` pairs that `deploy` expects. Requires `jq`.
#
# Optional pass-through vars:  make deploy-dev AWS_PROFILE=myprofile AWS_REGION=us-east-1
PROFILE_ARG = $(if $(AWS_PROFILE),--profile $(AWS_PROFILE),)
REGION_ARG  = $(if $(AWS_REGION),--region $(AWS_REGION),)

# $(call cfn_params,<params-file>) -> "Key=Value Key=Value ..."
cfn_params = $(shell jq -r '.Parameters[] | "\(.ParameterKey)=\(.ParameterValue)"' $(1) | tr '\n' ' ')

deploy-dev:
	aws cloudformation deploy \
		--template-file infra/template.yaml \
		--stack-name text-to-sql-agent-dev \
		--parameter-overrides $(call cfn_params,infra/parameters/dev.json) \
		--capabilities CAPABILITY_NAMED_IAM \
		--no-fail-on-empty-changeset \
		$(PROFILE_ARG) $(REGION_ARG)

deploy-staging:
	aws cloudformation deploy \
		--template-file infra/template.yaml \
		--stack-name text-to-sql-agent-staging \
		--parameter-overrides $(call cfn_params,infra/parameters/staging.json) \
		--capabilities CAPABILITY_NAMED_IAM \
		--no-fail-on-empty-changeset \
		$(PROFILE_ARG) $(REGION_ARG)

deploy-prod:
	aws cloudformation deploy \
		--template-file infra/template.yaml \
		--stack-name text-to-sql-agent-prod \
		--parameter-overrides $(call cfn_params,infra/parameters/prod.json) \
		--capabilities CAPABILITY_NAMED_IAM \
		--no-fail-on-empty-changeset \
		$(PROFILE_ARG) $(REGION_ARG)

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
