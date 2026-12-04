# Working on Soil Planner

## Repository workflow

- Work in the primary checkout. Start each agreed prototype step on a new branch from the merged `main`. Tell the owner if anything prevents working in this directory. The owner reviews, commits, pushes and merges the changes.
- Keep each step independently testable. Prefer a small model for routine delegated work, such as terminology changes. Use a stronger reviewer when a change involves persistence, concurrency or compatibility.
- Use **test farming** as the display name for the synthetic farm in the UI, API fixtures and examples. In Russian documentation, describe the fixtures and source as test data and a test ERP. Preserve the names and IDs captured in historical test evidence.

## Local development and verification

- The project uses FastAPI, PostgreSQL, a Celery worker with RabbitMQ, and a React frontend. The optional `erp` Compose profile starts the test ERP. The shared HTTP contract and the import API are described in [the ERP contract](docs/prototype/erp-contract.md).
- Compose defaults to `./demo/data`. Set `SOIL_DATA_DIR` to use another export. Use a separate Compose project and test database when verifying migrations, concurrency or service restarts.
- Run backend and ERP contract tests with `python -m pytest` from the repository root. The full suite uses PostgreSQL and the reference CSV files under `backend/data`. Use `pnpm build` from `frontend/` for frontend changes.
- Keep the defense scenario, acceptance cases and run evidence in [docs/prototype](docs/prototype/README.md). Use one application build for the defense run and record its commit, environment and actual outcomes.
