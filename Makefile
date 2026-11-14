# Commandes d'entrée. Depuis la racine : make <cible>. Sous Windows, dans WSL2 ou Git Bash (make requis).
SHELL := /bin/sh
COMPOSE := docker compose --env-file .env -f docker/docker-compose.yml
KIBANA_URL ?= http://localhost:5601/app/dashboards

.PHONY: help setup test lint build up down run deploy smoke demo record publish replay undeploy

help: ## Liste des cibles
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | sed -E 's/:.*## /\t/' | sort

setup: ## Outils + déploiement kind via Ansible (WSL2 / Linux)
	ansible-playbook -i deploy/ansible/inventory.ini deploy/ansible/playbook.yml

test: ## Tests unitaires et ruff
	uv run pytest -q
	uv run ruff check .
	uv run ruff format --check .

lint: ## Chart Helm et compose
	helm lint deploy/helm/osint
	$(COMPOSE) config --quiet

build: ## Image osint-risk:local
	docker build -f docker/Dockerfile -t osint-risk:local .

up: ## Pile complète en compose (Elasticsearch, Kibana, MCP, dashboards)
	$(COMPOSE) up -d --wait

run: ## Une exécution du pipeline dans compose
	$(COMPOSE) run --rm agents

down: ## Arrêt de la pile compose, données conservées
	$(COMPOSE) down

deploy: ## Cluster kind + chart Helm
	sh scripts/deploy_kind.sh

smoke: ## Test de fumée du déploiement kind
	sh scripts/smoke.sh

demo: ## Démo : une exécution en mode replay sur kind, puis Kibana
	kubectl -n osint delete job demo --ignore-not-found
	kubectl -n osint create job --from=cronjob/osint-agents demo
	kubectl -n osint wait --for=condition=complete job/demo --timeout=600s
	kubectl -n osint logs job/demo | grep run_finished
	@echo "Kibana : kubectl -n osint port-forward svc/osint-kibana 5601:5601  puis  $(KIBANA_URL)"

RECORD_DIR ?= data/replay/$(shell date +%Y-%m-%d)

record: ## Enregistrer une exécution avec la vraie clé Gemini (compose), dans RECORD_DIR
	mkdir -p $(RECORD_DIR)
	REPLAY_HOST_DIR=$(RECORD_DIR) OSINT_MODE=record $(COMPOSE) up -d --wait mcp
	REPLAY_HOST_DIR=$(RECORD_DIR) OSINT_MODE=record $(COMPOSE) run --rm agents

publish: ## Réduire RECORD_DIR en données publiables dans data/demo (sans corps d'articles ni images)
	uv run python scripts/publish_demo.py --source $(RECORD_DIR) --target data/demo

replay: ## Rejouer data/demo sans clé ni réseau (compose)
	OSINT_MODE=replay $(COMPOSE) up -d --wait mcp
	OSINT_MODE=replay $(COMPOSE) run --rm agents

undeploy: ## Supprimer le cluster kind
	kind delete cluster --name osint
