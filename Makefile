# =============================================================================
#  battleship-game - ft_transcendence
#  Run `make` (or `make help`) to list every available command.
# =============================================================================

COMPOSE  := docker compose
BACKEND  := backend

# LAN IP of this computer (macOS: ipconfig, Linux: hostname -I). Nginx adds it
# to the TLS certificate and Django to ALLOWED_HOSTS and CSRF_TRUSTED_ORIGINS,
# so a second computer can play at https://<HOST_IP>:8443.
# Override it with: make up HOST_IP=192.168.1.42
HOST_IP ?= $(shell ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || hostname -I 2>/dev/null | awk '{print $$1}')
export HOST_IP

# uv image used when uv is not installed locally (same version as backend/Dockerfile).
UV_IMAGE := ghcr.io/astral-sh/uv:0.13.6-python3.13-trixie-slim
# Looks in PATH first, then in the default uv install location (~/.local/bin).
UV_LOCAL := $(shell command -v uv 2>/dev/null || ls $(HOME)/.local/bin/uv 2>/dev/null)

# Optional service filter, e.g. `make logs s=backend`
s ?=

# Colors
GREEN  := \033[0;32m
YELLOW := \033[0;33m
RED    := \033[0;31m
BLUE   := \033[0;34m
ORANGE := \033[38;5;208m
CYAN   := \033[1;36m
BOLD   := \033[1m
DIM    := \033[2m
RESET  := \033[0m

.DEFAULT_GOAL := help

.PHONY: help up down build re restart ps logs lock check-env \
        migrate makemigrations shell clean fclean urls lan archive-logs \
        restore-logs demo-retention waf-test vault-status vault-unseal \
        secret vault-rotate google-secret email-secret vault-audit backup show-backups restore

# -----------------------------------------------------------------------------
#  Help
# -----------------------------------------------------------------------------

help: ## Show this help
	@printf "\n$(BOLD)battleship-game$(RESET) - available commands:\n\n"
	@awk 'BEGIN {FS = ":.*## "} /^[a-zA-Z_-]+:.*## / { printf "  $(ORANGE)%-16s$(RESET) %s\n", $$1, $$2 }' $(MAKEFILE_LIST)
	@printf "\nOptional: $(YELLOW)s=<service>$(RESET) for logs/restart (e.g. make logs s=backend)\n"
	@printf "          $(YELLOW)HOST_IP=<ip>$(RESET) for up, LAN address for other computers (detected: $(CYAN)%s$(RESET))\n\n" "$(or $(HOST_IP),none)"

# -----------------------------------------------------------------------------
#  Lifecycle
# -----------------------------------------------------------------------------

up: check-env lock ## Sync uv.lock, build images and start every container (detects the LAN IP)
	@printf "$(GREEN)>> Building and starting containers...$(RESET)\n"
	@$(COMPOSE) up -d --build
	@$(MAKE) --no-print-directory urls

build: check-env lock ## Sync uv.lock and build images (without starting)
	@printf "$(GREEN)>> Building images...$(RESET)\n"
	@$(COMPOSE) build

down: ## Stop and remove containers (data volumes are kept)
	@printf "$(YELLOW)>> Stopping containers...$(RESET)\n"
	@$(COMPOSE) down

restart: ## Restart all containers, or one with s=<service> (keeps the LAN IP of the last up)
	@$(COMPOSE) restart $(s)

re: down up ## Stop everything and start again (rebuild)

# -----------------------------------------------------------------------------
#  Dependencies
# -----------------------------------------------------------------------------

lock: ## Update backend/uv.lock from backend/pyproject.toml
	@printf "$(GREEN)>> Syncing backend/uv.lock with pyproject.toml...$(RESET)\n"
ifdef UV_LOCAL
	@cd $(BACKEND) && $(UV_LOCAL) lock
else
	@printf "$(YELLOW)   uv not installed locally, using the $(UV_IMAGE) image$(RESET)\n"
	@docker run --rm -v "$(CURDIR)/$(BACKEND):/app" -w /app $(UV_IMAGE) uv lock
endif

check-env:
	@if [ ! -f .env ]; then \
		printf "$(RED)>> .env not found.$(RESET) Create it with: cp .env.example .env\n"; \
		exit 1; \
	fi
	@if grep -qE '^[A-Z_]*(PASSWORD|SECRET)[A-Z_]*=' .env; then \
		printf "$(RED)>> .env still contains passwords or secrets.$(RESET) They now live in Vault: cp .env.example .env\n"; \
		exit 1; \
	fi

# -----------------------------------------------------------------------------
#  Inspection
# -----------------------------------------------------------------------------

ps: ## List containers and their status
	@$(COMPOSE) ps

logs: ## Follow logs of all containers, or one with s=<service>
	@$(COMPOSE) logs -f $(s)

lan: ## Print the address another computer on the network uses to play
	@if [ -z "$(HOST_IP)" ]; then \
		printf "$(RED)>> LAN IP not detected.$(RESET) Set it by hand: make up HOST_IP=<ip>\n"; \
		exit 1; \
	fi
	@printf "\n  $(BOLD)Play from another computer$(RESET) $(DIM)(same network)$(RESET)\n"
	@printf "    $(CYAN)https://$(HOST_IP):8443$(RESET)\n"
	@printf "  $(DIM)Open it on the other computer and accept the certificate warning.$(RESET)\n"
	@printf "  $(DIM)Changed network? Run make up first so this IP is used.$(RESET)\n\n"

urls: ## Print the URLs of every service
	@printf "\n$(BOLD)  battleship-game$(RESET) $(DIM)- services$(RESET)\n"
	@printf "$(DIM)  ----------------------------------------------$(RESET)\n"
	@printf "  $(BOLD)App$(RESET) $(DIM)(self-signed certificate: accept the browser warning)$(RESET)\n"
	@printf "    %-13s $(CYAN)%s$(RESET)\n" "Game"        "https://localhost:8443"
	@printf "    %-13s $(CYAN)%s$(RESET)\n" "Health"      "https://localhost:8443/api/health/"
	@printf "  $(BOLD)Monitoring$(RESET)\n"
	@printf "    %-13s $(CYAN)%s$(RESET)\n" "Grafana"     "https://localhost:8443/grafana/"
	@printf "    %-13s $(CYAN)%s$(RESET)\n" "Prometheus"  "https://localhost:8443/prometheus/targets"
	@printf "  $(BOLD)Logs$(RESET)\n"
	@printf "    %-13s $(CYAN)%s$(RESET)\n" "Kibana"        "https://localhost:8443/kibana/"
	@printf "$(DIM)  ----------------------------------------------$(RESET)\n\n"

# -----------------------------------------------------------------------------
#  Logs (ELK)
# -----------------------------------------------------------------------------

archive-logs: ## Snapshot the ELK logs now and save them in backups/logs/*.tar.gz
	@mkdir -p backups/logs
	@f=backups/logs/elk-logs-$$(date +%Y%m%d-%H%M%S).tar.gz; \
	if $(COMPOSE) exec -T elasticsearch sh /with-secrets.sh ELASTIC_PASSWORD=/run/secrets/elastic_password -- bash /es-scripts/archive-logs.sh > "$$f"; then \
		printf "$(GREEN)>> Logs archived:$(RESET) %s (%s)\n" "$$f" "$$(du -h "$$f" | cut -f1)"; \
	else \
		rm -f "$$f"; \
		printf "$(RED)>> Archiving failed$(RESET) (is the stack running? make ps)\n"; \
		exit 1; \
	fi

restore-logs: ## Restore an archive as battleship-logs-restored-* (f=<file>, default: latest)
	@f="$(f)"; [ -n "$$f" ] || f=$$(ls -t backups/logs/*.tar.gz 2>/dev/null | head -n 1); \
	if [ -z "$$f" ] || [ ! -f "$$f" ]; then \
		printf "$(RED)>> No archive found.$(RESET) Create one with: make archive-logs\n"; \
		exit 1; \
	fi; \
	printf "$(GREEN)>> Restoring %s...$(RESET)\n" "$$f"; \
	if $(COMPOSE) exec -T elasticsearch sh /with-secrets.sh ELASTIC_PASSWORD=/run/secrets/elastic_password -- bash /es-scripts/restore-logs.sh < "$$f"; then \
		printf "$(GREEN)>> Restored.$(RESET) Kibana > Discover > Battleship logs, search: _index : battleship-logs-restored-*\n"; \
	else \
		printf "$(RED)>> Restore failed$(RESET)\n"; \
		exit 1; \
	fi

demo-retention: ## Create an 8-day-old log index to watch the 7-day retention delete it
	@$(COMPOSE) exec -T elasticsearch sh /with-secrets.sh ELASTIC_PASSWORD=/run/secrets/elastic_password -- bash /es-scripts/retention-demo.sh

waf-test: ## Run the WAF and Nginx hardening test suite against https://localhost:8443
	@./infra/nginx/tools/waf-test.sh

# -----------------------------------------------------------------------------
#  Vault helpers
# -----------------------------------------------------------------------------

vault-status: ## Show Vault seal and initialization status
	@$(COMPOSE) exec -T vault sh -c 'VAULT_ADDR=https://127.0.0.1:8200 VAULT_CACERT=/vault/tls/ca.crt vault status' || true

vault-unseal: ## Manually unseal Vault (prompts for unseal key)
	@printf "Enter Vault unseal key: "; \
	stty -echo; read -r key; stty echo; printf "\n"; \
	$(COMPOSE) exec -T vault sh -c 'VAULT_ADDR=https://127.0.0.1:8200 VAULT_CACERT=/vault/tls/ca.crt vault operator unseal "$$1"' _ "$$key"

secret: ## Print credentials for a service (e.g. make secret s=grafana|prometheus|elastic)
	@case "$(s)" in \
		grafana) \
			printf "user: %s\npass: %s\n" \
				"$$($(COMPOSE) exec -T vault-agent cat /run/out/grafana/admin_user)" \
				"$$($(COMPOSE) exec -T vault-agent cat /run/out/grafana/admin_password)" ;; \
		prometheus|nginx) \
			printf "user: %s\npass: %s\n" \
				"$$($(COMPOSE) exec -T vault-agent cat /run/out/nginx/prometheus_user)" \
				"$$($(COMPOSE) exec -T vault-agent cat /run/out/nginx/prometheus_password)" ;; \
		elastic|elk) \
			printf "user: elastic\npass: %s\n" \
				"$$($(COMPOSE) exec -T vault-agent cat /run/out/elk/elastic_password)" ;; \
		*) \
			printf "$(RED)>> Specify s=grafana, s=prometheus, or s=elastic$(RESET)\n"; exit 1 ;; \
	esac

define VAULT_OP_LOGIN
	token="$${VAULT_TOKEN:-}"; \
	if [ -z "$$token" ]; then \
		if [ -r secrets/vault/operator-role-id ] && [ -r secrets/vault/operator-secret-id ]; then \
			role_id=$$(cat secrets/vault/operator-role-id); \
			secret_id=$$(cat secrets/vault/operator-secret-id); \
		else \
			role_id=$$($(COMPOSE) run --rm --no-deps --entrypoint sh vault-init -c 'cat /secrets/vault/operator-role-id 2>/dev/null || true' 2>/dev/null || true); \
			secret_id=$$($(COMPOSE) run --rm --no-deps --entrypoint sh vault-init -c 'cat /secrets/vault/operator-secret-id 2>/dev/null || true' 2>/dev/null || true); \
		fi; \
		if [ -n "$$role_id" ] && [ -n "$$secret_id" ]; then \
			token=$$($(COMPOSE) exec -T vault sh -c \
				'VAULT_ADDR=https://127.0.0.1:8200 VAULT_CACERT=/vault/tls/ca.crt vault write -field=token auth/approle/login role_id="$$1" secret_id="$$2"' _ "$$role_id" "$$secret_id"); \
		fi; \
	fi; \
	if [ -z "$$token" ]; then \
		printf "Enter operator VAULT_TOKEN: "; \
		stty -echo; read -r token; stty echo; printf "\n"; \
	fi
endef

vault-rotate: ## Rotate a service secret in Vault and apply it (e.g. make vault-rotate s=grafana)
	@if [ "$(s)" != "grafana" ]; then \
		printf "$(RED)>> Supported target: s=grafana$(RESET)\n"; exit 1; \
	fi; \
	$(VAULT_OP_LOGIN); \
	new_pw=$$(openssl rand -hex 16); \
	$(COMPOSE) exec -T -e VAULT_TOKEN="$$token" vault sh -c \
		'VAULT_ADDR=https://127.0.0.1:8200 VAULT_CACERT=/vault/tls/ca.crt vault kv patch secret/grafana admin_password="$$1"' _ "$$new_pw" \
		|| { printf "$(RED)>> Vault refused the update.$(RESET)\n"; exit 1; }; \
	i=0; cur=""; \
	while [ $$i -lt 20 ]; do \
		cur=$$($(COMPOSE) exec -T vault-agent cat /run/out/grafana/admin_password 2>/dev/null || true); \
		[ "$$cur" = "$$new_pw" ] && break; \
		sleep 1; \
		i=$$((i + 1)); \
	done; \
	[ "$$cur" = "$$new_pw" ] || { printf "$(RED)>> vault-agent did not render the new password within 20s.$(RESET)\n"; exit 1; }; \
	$(COMPOSE) exec -T grafana grafana cli admin reset-admin-password "$$new_pw"; \
	printf "$(GREEN)>> Rotated grafana admin_password and updated Grafana.$(RESET)\n"

define VAULT_PATCH_BACKEND
	@printf "Enter $(1): "; \
	stty -echo; read -r val; stty echo; printf "\n"; \
	[ -n "$$val" ] || { printf "$(RED)>> Secret cannot be empty.$(RESET)\n"; exit 1; }; \
	$(VAULT_OP_LOGIN); \
	$(COMPOSE) exec -T -e VAULT_TOKEN="$$token" vault sh -c \
		'VAULT_ADDR=https://127.0.0.1:8200 VAULT_CACERT=/vault/tls/ca.crt vault kv patch secret/backend "$(2)=$$1"' _ "$$val" \
		|| { printf "$(RED)>> Vault refused the update.$(RESET)\n"; exit 1; }; \
	i=0; cur=""; \
	while [ $$i -lt 20 ]; do \
		cur=$$($(COMPOSE) exec -T vault-agent cat /run/out/backend/$(2) 2>/dev/null || true); \
		[ "$$cur" = "$$val" ] && break; \
		sleep 1; \
		i=$$((i + 1)); \
	done; \
	[ "$$cur" = "$$val" ] || { printf "$(RED)>> vault-agent did not render the new secret within 20s.$(RESET)\n"; exit 1; }; \
	$(COMPOSE) restart $(BACKEND); \
	printf "$(GREEN)>> Stored $(2) in Vault and restarted $(BACKEND).$(RESET)\n"
endef

google-secret: ## Store Google OAuth client secret in Vault and restart backend
	$(call VAULT_PATCH_BACKEND,GOOGLE_CLIENT_SECRET,google_client_secret)

email-secret: ## Store SMTP app password in Vault and restart backend
	$(call VAULT_PATCH_BACKEND,EMAIL_HOST_PASSWORD,email_host_password)

vault-audit: ## Show recent entries from the Vault audit log
	@$(COMPOSE) exec -T vault tail -n 50 /vault/logs/audit.log

# -----------------------------------------------------------------------------
#  Database backups (PostgreSQL), see docs/backups.md
# -----------------------------------------------------------------------------

backup: ## Back up the database now into backups/postgres/ (automatic: every day)
	@$(COMPOSE) exec -T db-backup sh /scripts/backup.sh \
		|| { printf "$(RED)>> Backup failed$(RESET) (is the stack running? make ps)\n"; exit 1; }

show-backups: ## List the database backups, newest first
	@if ls backups/postgres/*.dump > /dev/null 2>&1; then \
		ls -lht backups/postgres/*.dump | awk '{print "  " $$5 "\t" $$6 " " $$7 " " $$8 "\t" $$9}'; \
	else \
		printf "$(YELLOW)>> No backups yet.$(RESET) Make one with: make backup\n"; \
	fi

restore: ## Replace the database with a backup (f=<file>, default: latest); saves the current one first
	@printf "$(RED)>> This replaces the whole database with %s.$(RESET)\n" "$(or $(f),the latest backup)"
	@printf "   The current database is saved first as battleship-pre-restore-*.dump. Type yes to go on: "; \
	read answer; [ "$$answer" = "yes" ] || { printf "Cancelled.\n"; exit 1; }
	@printf "$(YELLOW)>> Stopping the backend during the restore...$(RESET)\n"
	@$(COMPOSE) stop $(BACKEND) > /dev/null 2>&1
	@$(COMPOSE) exec -T db-backup sh /scripts/restore.sh $(notdir $(f)); \
	status=$$?; \
	printf "$(YELLOW)>> Starting the backend again...$(RESET)\n"; \
	$(COMPOSE) start $(BACKEND) > /dev/null 2>&1; \
	if [ $$status -eq 0 ]; then printf "$(GREEN)>> Restored.$(RESET)\n"; \
	else printf "$(RED)>> Restore failed$(RESET), the database was not changed.\n"; exit 1; fi

# -----------------------------------------------------------------------------
#  Django helpers (run inside the backend container)
# -----------------------------------------------------------------------------

migrate: ## Apply database migrations
	@$(COMPOSE) exec $(BACKEND) python manage.py migrate

makemigrations: ## Create new migrations from model changes
	@$(COMPOSE) exec $(BACKEND) python manage.py makemigrations

shell: ## Open a Django shell inside the backend container
	@$(COMPOSE) exec $(BACKEND) python manage.py shell

# -----------------------------------------------------------------------------
#  Cleanup
# -----------------------------------------------------------------------------

clean: ## Stop containers and remove orphans (data volumes are kept)
	@$(COMPOSE) down --remove-orphans

fclean: ## DANGER: also delete volumes (including vault_data!) and local images
	@printf "$(RED)>> WARNING: This will delete vault_data and destroy all stored secrets.$(RESET)\n"
	@printf "$(RED)>> Back up secrets/vault/init.json together with vault_data if you need to keep them.$(RESET)\n"
	@printf "$(RED)>> Removing containers, volumes and local images...$(RESET)\n"
	@$(COMPOSE) down -v --remove-orphans --rmi local
