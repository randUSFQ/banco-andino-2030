.PHONY: up down test policy lint demo
up:            ## Levantar el banco completo
	docker compose up --build -d
	@echo "Consola:  http://localhost:3000"
	@echo "Gateway:  http://localhost:8080/api/waves"
down:
	docker compose down -v
test:          ## Tests de ambos mundos (mismos comandos que el CI)
	cd core && python -m pytest tests -q
	cd siga && python -m pytest tests -q
policy:        ## Controles como código sobre el plan de olas
	python policy/check.py gateway/waves.yml
lint:
	ruff check core siga gateway policy
demo:          ## Demostración del doble débito vs idempotencia
	@bash labs/demo-l4.sh
