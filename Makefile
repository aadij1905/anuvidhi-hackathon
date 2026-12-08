# Anuviddhi. `make up && make seed && make demo` runs the whole thing in Docker.
VENV ?= api/.venv
PY := $(VENV)/bin/python
API ?= http://localhost:8000
export DEMO_TODAY ?= 2026-11-25

.PHONY: up down logs seed demo test test-e2e eval install dev-api dev-web gen-data record doctor tunnel

up:            ## build + start postgres, api, web
	docker compose up -d --build
	@echo "web: http://localhost:3000   api: $(API)/docs"

down:
	docker compose down

logs:
	docker compose logs -f api

seed:          ## reset DB to the demo starting state
	@T=$$(curl -sS -X POST $(API)/auth/login -H 'Content-Type: application/json' \
	  -d '{"name":"Gupta Hardware & Cement","password":"gupta123"}' | sed -n 's/.*"token":"\([^"]*\)".*/\1/p'); \
	curl -fsS -X POST -H "Authorization: Bearer $$T" $(API)/demo/reset && echo

demo:          ## run the 7-step demo script in a real browser (Playwright, offline mode)
	cd web && npx playwright install chromium && npx playwright test

install:       ## local dev without Docker (SQLite + local checkpointer)
	uv venv --python 3.11 $(VENV) && uv pip install --python $(PY) -e "api[dev]"
	cd web && npm install

test:          ## backend tests; rules must keep 100% line coverage
	cd api && $(abspath $(PY)) -m pytest -q --cov=app/rules --cov-report=term-missing --cov-fail-under=100

test-e2e: demo

eval:          ## evaluation harness -> api/app/eval/eval_report.json (shown on /eval)
	cd api && $(abspath $(PY)) -m app.eval.run_eval

dev-api:
	cd api && $(abspath $(PY)) -m uvicorn app.main:app --reload --port 8000

dev-web:
	cd web && npm run dev

gen-data:      ## regenerate synthetic bills, voice notes, 2B and fixture cache (deterministic)
	$(PY) data/seed/generate.py

record:        ## run the demo once ONLINE to record real LLM/ASR output into data/llm_cache.json
	DEMO_MODE=online $(MAKE) eval

doctor:        ## show which keys, phones and tools are configured (no secrets printed)
	@curl -fsS $(API)/setup/status | python3 -m json.tool

tunnel:        ## public HTTPS URL for the WhatsApp webhook (needs ngrok + `ngrok config add-authtoken ...`)
	ngrok http 8000
