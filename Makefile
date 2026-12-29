# Build, push and deploy the email agent to AWS. Full walkthrough: docs/deploy-aws.md
#
# Settings come from the environment or the command line, e.g.
#   make push AWS_REGION=eu-west-1
# Defaults: region from `aws configure`, account from the current AWS credentials,
# tag from the current git commit.

ifndef AWS_REGION
AWS_REGION := $(shell aws configure get region)
endif
ifndef AWS_ACCOUNT_ID
AWS_ACCOUNT_ID := $(shell aws sts get-caller-identity --query Account --output text)
endif

REPO      ?= email-agent
CLUSTER   ?= email-agent
NAMESPACE := email-agent
PLATFORM  ?= linux/arm64
TAG       ?= $(shell git rev-parse --short HEAD)$(shell git diff --quiet HEAD -- || echo -dirty)
REGISTRY  := $(AWS_ACCOUNT_ID).dkr.ecr.$(AWS_REGION).amazonaws.com
IMAGE     := $(REGISTRY)/$(REPO):$(TAG)

RENDER = sed -e "s|__IMAGE__|$(IMAGE)|g" -e "s|__AWS_REGION__|$(AWS_REGION)|g" -e "s|__AWS_ACCOUNT_ID__|$(AWS_ACCOUNT_ID)|g"

.PHONY: help config ecr login push cluster kubeconfig eso manifests deploy status logs

help: ## List the targets
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-11s %s\n", $$1, $$2}'

config: ## Show the values this Makefile will use
	@echo "AWS_REGION=$(AWS_REGION)"
	@echo "AWS_ACCOUNT_ID=$(AWS_ACCOUNT_ID)"
	@echo "IMAGE=$(IMAGE)"
	@echo "PLATFORM=$(PLATFORM)"

ecr: ## Create the ECR repository (once)
	@aws ecr describe-repositories --repository-names $(REPO) --region $(AWS_REGION) >/dev/null 2>&1 \
		&& echo "ECR repository $(REPO) already exists" \
		|| aws ecr create-repository --repository-name $(REPO) --region $(AWS_REGION) \
			--image-scanning-configuration scanOnPush=true --query repository.repositoryUri --output text

login: ## Log Docker in to ECR
	aws ecr get-login-password --region $(AWS_REGION) | docker login --username AWS --password-stdin $(REGISTRY)

push: login ## Build the image for $(PLATFORM) and push it as :$(TAG)
	docker buildx build --platform $(PLATFORM) -t $(IMAGE) --push .

cluster: ## Create the EKS cluster with eksctl (~20 min, starts AWS charges)
	$(RENDER) deploy/eksctl-cluster.yaml | eksctl create cluster -f -

kubeconfig: ## Point kubectl at the cluster
	aws eks update-kubeconfig --name $(CLUSTER) --region $(AWS_REGION)

eso: ## Install External Secrets Operator with Helm
	helm repo add external-secrets https://charts.external-secrets.io
	helm repo update external-secrets
	helm upgrade --install external-secrets external-secrets/external-secrets \
		--namespace external-secrets --create-namespace --wait

manifests: ## Print the Kubernetes manifests that `make deploy` applies
	@kubectl kustomize deploy/k8s | $(RENDER)

deploy: ## Apply the manifests with image :$(TAG) and wait for the rollout
	@aws ecr describe-images --repository-name $(REPO) --region $(AWS_REGION) --image-ids imageTag=$(TAG) >/dev/null 2>&1 \
		|| (echo "Image $(IMAGE) is not in ECR. Run 'make push' first." && exit 1)
	kubectl kustomize deploy/k8s | $(RENDER) | kubectl apply -f -
	kubectl -n $(NAMESPACE) rollout status deployment/poller --timeout=180s

status: ## Show the secret sync and the poller pod
	kubectl get clustersecretstore aws-secrets
	kubectl -n $(NAMESPACE) get externalsecret,secret,deployment,pods

logs: ## Follow the poller logs
	kubectl -n $(NAMESPACE) logs deployment/poller -f
