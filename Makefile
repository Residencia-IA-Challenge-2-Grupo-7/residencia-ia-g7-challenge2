# ==============================================================================
# MAKEFILE - ATALHOS RÁPIDOS MULTIPLATAFORMA (DevOps Grupo 7)
# ==============================================================================
# Ajuda os desenvolvedores a rodar testes, containers e infraestrutura
# sem precisar decorar comandos longos do Docker.

.PHONY: help up down test test-local logs clean demo-agentes demo-multimodal docs-check docs-serve

help:
	@echo "====================================================================="
	@echo "Orquestrador de Rolês - Comandos Rápidos da Equipe"
	@echo "====================================================================="
	@echo "  make test        - Executa a suíte de testes completa DENTRO do Docker"
	@echo "  make test-local  - Executa os testes no ambiente local (venv)"
	@echo "  make up          - Sobe todos os containers em segundo plano (Postgres + App)"
	@echo "  make down        - Para todos os containers do Docker"
	@echo "  make logs        - Exibe os logs dos containers em tempo real"
	@echo "  make clean       - Limpa caches e arquivos temporários do Python"
	@echo "  make demo-agentes - Roda a demonstração dos agentes nos 2 cenários da #66 (OFFLINE=1: sem LLM)"
	@echo "  make demo-multimodal - Roda a demonstração de texto e voz da semana 5 (OFFLINE=1: sem rede)"
	@echo "  make docs-check  - Valida o portal MkDocs (--strict) e o mapa da arquitetura (checar.mjs)"
	@echo "  make docs-serve  - Sobe o portal MkDocs localmente com live-reload"
	@echo "====================================================================="

# Detecta automaticamente o pytest do venv caso não esteja no PATH
VENV_PYTEST := $(shell which pytest 2>/dev/null || echo ./.venv/bin/pytest)

# Executa testes dentro do container Docker oficial
test:
	docker compose run --rm app pytest -v tests

# Executa testes direto na máquina local (detecta venv automaticamente)
test-local:
	ROLES_REPOSITORIO=memoria OFFLINE=1 LANGFUSE_TRACING_ENABLED=false PYTHONPATH=. $(VENV_PYTEST) -v tests

# Demonstração do sistema multiagentes (issue #74); OFFLINE=1 roda sem LLM, só com as reservas por regras
demo-agentes:
	PYTHONPATH=. python scripts/demo_multiagente.py $(if $(OFFLINE),--offline,)

# Demonstração multimodal da semana 5 (ADR 0017); OFFLINE=1 roda sem rede, com a transcrição simulada
demo-multimodal:
	PYTHONPATH=. python scripts/demo_multimodal.py $(if $(OFFLINE),--offline,)

# Sobe os containers (Postgres com pgvector e App)
up:
	docker compose up -d

# Para todos os serviços
down:
	docker compose down

# Acompanha logs dos containers
logs:
	docker compose logs -f

# Limpa caches locais
clean:
	find . -type d -name "__pycache__" -exec rm -rf {} +
	find . -type d -name ".pytest_cache" -exec rm -rf {} +

# Valida o portal MkDocs (--strict) e o mapa da arquitetura
docs-check:
	mkdocs build --strict -d /tmp/mkdocs-site
	node docs/arquitetura/checar.mjs

# Sobe o portal MkDocs localmente
docs-serve:
	mkdocs serve
