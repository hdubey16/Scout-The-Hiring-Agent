# One command to run every quality gate:  make check
# Browser end-to-end tests (needs a frontend build):  make e2e
PY := .venv/bin
.PHONY: check format lint types deadcode test secrets verify e2e

check: format lint types deadcode test secrets verify
	@echo "== all checks passed"

format:
	@echo "== format"
	$(PY)/ruff format --check .
	cd frontend && npx prettier --check --log-level warn src e2e

lint:
	@echo "== lint"
	$(PY)/ruff check .
	cd frontend && npx oxlint --deny-warnings src e2e

types:
	@echo "== types"
	cd backend && ../$(PY)/mypy
	cd frontend && npx tsc -b

deadcode:
	@echo "== dead code"
	$(PY)/vulture backend/src backend/api backend/scripts backend/vulture_whitelist.py --min-confidence 60
	cd backend && ../$(PY)/deptry .
	cd frontend && npx knip

test:
	@echo "== tests"
	$(PY)/pytest -q -p no:cacheprovider
	cd frontend && npx vitest run

secrets:
	@echo "== secret scan (whole git history)"
	bash backend/scripts/scan_secrets.sh

verify:
	@echo "== verify samples"
	$(PY)/python backend/scripts/verify_brief.py samples/clear_data_analyst_bangalore samples/ambiguous_engineer_texas

e2e:
	cd frontend && npm run build && npx playwright test
