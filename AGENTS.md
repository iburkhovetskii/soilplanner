# Working on Soil Planner

- Work in the primary checkout. Start each agreed prototype step on a new branch from the merged `main`. Tell the owner if anything prevents working in this directory. The owner reviews, commits, pushes and merges the changes.
- Keep each step independently testable. Prefer a small model for routine delegated work, such as terminology changes. Use a stronger reviewer when a change involves persistence, concurrency or compatibility.
- Use **test farming** as the display name for the synthetic farm in the UI, API fixtures and examples. In Russian documentation, describe the fixtures and source as test data and a test ERP. Preserve the names and IDs captured in historical test evidence.
- The project uses FastAPI, PostgreSQL, a Celery worker with RabbitMQ, and a React frontend. The optional `erp` Compose profile starts the test ERP. The shared HTTP contract and the import API are described in [the ERP contract](docs/prototype/erp-contract.md).
- For a local demo, set `SOIL_DATA_DIR=./demo/data`. Use a separate Compose project and a test database when verifying migrations, concurrency or service restarts. The backend reloads code from the working directory in development.
- Run backend and ERP contract tests with `python -m pytest` from the repository root. The full suite uses PostgreSQL and the reference CSV files under `backend/data`. Use `pnpm build` from `frontend/` for frontend changes.
- Keep the defense scenario, acceptance cases and run evidence in [docs/prototype](docs/prototype/README.md). Record the build and actual outcome for new evidence.
