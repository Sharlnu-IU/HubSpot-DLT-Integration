# Test Results & Evidence

This folder documents the environment setup and the successful extraction of the 5 test deals.

## Contents

| File                     | What it shows                                                       |
|--------------------------|---------------------------------------------------------------------|
| `credentials.md`         | Hub ID, private app, the 5 test deals + IDs, verification checklist |
| `health.json`            | `GET /api/health` response (service healthy)                        |
| `scan-start.json`        | `POST /api/scan/start` response (`202 Accepted`)                    |
| `scan-status.json`       | `GET /api/scan/{id}/status` showing `completed`, `recordsExtracted: 5` |
| `results.json`           | `GET /api/results/{id}/result?tableName=hubspot_deals` (extracted rows) |
| `db-verification.txt`    | psql output: the 5 rows + row count from `hubspot_deals_<hubId>.hubspot_deals` |
| `service-logs.txt`       | `docker compose logs` excerpt covering a full extraction run        |

## How this was verified

1. **Health** — `GET /api/health` → `"status": "healthy"`.
2. **Extraction** — started a scan (`scanId: hubspot-deals-scan-001`, `type: ["deal"]`), polled to `completed`.
3. **Count** — `SELECT COUNT(*)` on `hubspot_deals_<hubId>.hubspot_deals` returned **5**.
4. **Correctness** — all 5 rows match the deal IDs and amounts recorded in `credentials.md`.
5. **Swagger** — interactive docs served at `http://localhost:5200/doc`.
6. **Restart-safe** — data persists after `docker compose restart`.
