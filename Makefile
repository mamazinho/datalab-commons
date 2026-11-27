.PHONY: help lint test update-deps delete_pycache release

help: ## Mostra os comandos disponíveis
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-20s\033[0m %s\n", $$1, $$2}'

lint: ## Roda o pre-commit em todos os arquivos
	@uv run pre-commit install
	@uv run pre-commit run -a -v

test: ## Roda a suíte com cobertura
	@uv run --all-extras pytest --cov --cov-report=term-missing -ra

update-deps: ## Atualiza as dependências
	@uv sync --upgrade
	@uv lock --upgrade

delete-pycache:
	@find . -type d -name "__pycache__" -exec rm -rf {} +

release: ## Publica a versão do pyproject.toml como a tag vX.Y.Z, com as notas do CHANGES.rst
	@./scripts/release.sh
