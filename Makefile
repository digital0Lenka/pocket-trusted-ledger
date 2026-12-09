.PHONY: up down logs test unit reset smoke-real

up:            ## build and start db + bank + api + web (http://localhost:3000)
	docker compose up --build -d

down:          ## stop everything (add -v manually to drop the database volume)
	docker compose down

logs:          ## follow the readable emoji pipeline logs of api and bank
	docker compose logs -f api bank

unit:          ## api unit tests (no database needed)
	docker compose run --rm --no-deps api pytest -v

test:          ## e2e suite against an isolated stack with the ai-stub (no AI quota used)
	docker compose --profile test build e2e api-test bank-test ai-stub
	docker compose --profile test run --rm e2e; status=$$?; \
	docker compose --profile test rm -sfv e2e api-test bank-test ai-stub db-test >/dev/null 2>&1; exit $$status

reset:         ## wipe and reseed demo data (api must be running)
	curl -s -X POST http://localhost:8000/api/demo/reset

smoke-real:    ## hit the REAL jev + Gemini using the keys from .env
	docker compose run --rm --no-deps -v "$(CURDIR)/scripts:/scripts:ro" api python /scripts/smoke_real.py
