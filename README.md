# HubSpot Deals ETL Service

An asynchronous data-extraction service that pulls **deals** from the HubSpot CRM v3 API and loads them into PostgreSQL using [DLT](https://dlthub.com/). Built on a Flask-RESTX API with a full scan lifecycle (start → poll → results), cursor-based pagination, checkpointing, and multi-tenant isolation.

Generated from the DLT Generator template and customized for the HubSpot Deals use case.

---

## Architecture

```
Client ──HTTP──> Flask-RESTX API ──> ExtractionService ──> DLT pipeline ──> PostgreSQL
                       │                     │
                       │                     └── HubSpotDealsAPIService ──HTTPS──> HubSpot CRM v3
                       └── async scan jobs (start / status / results / cancel / remove)
```

- **API layer** (`api/`): REST endpoints, request validation (Marshmallow), Swagger UI.
- **Services** (`services/`): `hubspot_api_service.py` (HubSpot client), `data_source.py` (DLT resource + transform), `extraction_service.py` (orchestration), `job_service.py`, `database_service.py`.
- **Storage**: PostgreSQL, one dataset (schema) per tenant — `hubspot_deals_<hubId>`.
- **Containerization**: Docker Compose with separate dev / stage / prod profiles.

---

## Prerequisites

- Docker Desktop (Docker Engine + Docker Compose v2)
- A HubSpot developer **test account** with a **private app** that has the `crm.objects.deals.read` scope, and its access token
- Your HubSpot **Hub ID** (used as `organizationId`)

---

## Project Structure

```
hubspot-deals-etl/
├── api/                  # Flask-RESTX routes, schemas, swagger models
├── services/             # HubSpot client, DLT data source, extraction/job/db services
├── models/               # SQLAlchemy models (scan_jobs) + DB helpers
├── docs/                 # API integration, DB schema, and API docs
├── test-results/         # Setup record + extraction evidence
├── docker-compose.yml    # dev / stage / prod services
├── Dockerfile.dev|stage|prod
├── config.py             # Environment-driven configuration
├── app.py                # Application entrypoint
├── .env.example          # Environment template (copy to .env)
└── README.md
```

---

## Setup & Installation

```bash
# 1. Clone the repository
git clone <your-repo-url>
cd hubspot-deals-etl

# 2. Create your .env from the template
cp .env.example .env        # PowerShell: Copy-Item .env.example .env

# 3. Set your HubSpot token in .env
#    HUBSPOT_ACCESS_TOKEN=pat-na1-xxxx...
#    (the .env file is git-ignored and must never be committed)
```

> **Note:** the running containers are configured by `docker-compose.yml` (the dev service already targets Postgres, port 5200, and the deals schema). `.env` is used when running the app outside Docker.

---

## Running the Service

```bash
# Build and start dev services (API + PostgreSQL) in the background
docker compose up -d --build

# Confirm everything is healthy
docker compose ps
curl http://localhost:5200/api/health
```

A healthy response looks like:
```json
{ "status": "healthy", "service": "hubspot_deals_pipeline_dev",
  "pipeline": { "destination_type": "postgres", "supports_checkpoints": true } }
```

Stop the stack with `docker compose down` (add `-v` to also drop the database volume).

---

## Configuration

| Environment | API base URL                | Swagger UI                 | Postgres port |
|-------------|-----------------------------|----------------------------|---------------|
| Development | `http://localhost:5200/api` | `http://localhost:5200/doc`| `5432`        |
| Staging     | `http://localhost:5201/api` | `http://localhost:5201/doc`| `5433`        |
| Production  | `http://localhost:5202/api` | `http://localhost:5202/doc`| `5434`        |

Key `.env` variables: `HUBSPOT_ACCESS_TOKEN`, `API_BASE_URL` (`https://api.hubapi.com`), `API_TIMEOUT`, `DLT_PIPELINE_NAME`, `DB_SCHEMA`, `DB_*` credentials. See `.env.example` for the full list.

---

## API Usage

All endpoints are served under the `/api` prefix. Interactive docs: `http://localhost:5200/doc`.

| Method   | Endpoint                              | Description                        |
|----------|---------------------------------------|------------------------------------|
| `GET`    | `/api/health`                         | Service health                     |
| `POST`   | `/api/scan/start`                     | Start a deal extraction            |
| `GET`    | `/api/scan/{scanId}/status`           | Scan status / progress             |
| `POST`   | `/api/scan/{scanId}/cancel`           | Cancel a running scan              |
| `POST`   | `/api/scan/{scanId}/pause`            | Pause a running scan (checkpoints) |
| `GET`    | `/api/scan/list`                      | List scans (paginated)             |
| `GET`    | `/api/scan/statistics`                | Aggregate scan stats               |
| `GET`    | `/api/results/{scanId}/tables`        | Tables produced by a scan          |
| `GET`    | `/api/results/{scanId}/result`        | Paginated results (`?tableName=`)  |
| `DELETE` | `/api/scan/{scanId}/remove`           | Remove a scan and its data         |

### Start an extraction

`POST /api/scan/start` — the body is wrapped in a `config` object; `type` must be `["deal"]`:

```json
{
  "config": {
    "scanId": "hubspot-deals-scan-001",
    "organizationId": "<your-hub-id>",
    "type": ["deal"],
    "auth": { "accessToken": "pat-na1-xxxx" },
    "filters": {
      "properties": ["dealname","amount","dealstage","pipeline","dealtype",
                     "closedate","createdate","hs_lastmodifieddate",
                     "hubspot_owner_id","description"],
      "includeArchived": false
    }
  }
}
```

Returns `202 Accepted`. The response does **not** include a job id — track the scan by the `scanId` you supplied.

### Poll status, then read results

```bash
curl http://localhost:5200/api/scan/hubspot-deals-scan-001/status
# once status == completed:
curl "http://localhost:5200/api/results/hubspot-deals-scan-001/tables"
curl "http://localhost:5200/api/results/hubspot-deals-scan-001/result?tableName=hubspot_deals&limit=100"
```

> **Note:** the results endpoint defaults `tableName` to `users`; always pass `?tableName=hubspot_deals` for this service (or read the exact name from the `/tables` endpoint).

---

## Data Model

Deals are loaded into a per-tenant schema `hubspot_deals_<hubId>`, table `hubspot_deals`. HubSpot's nested `properties` are flattened into typed columns, with type conversion (amounts → numeric, dates → timestamp), plus ETL metadata on every row:

`id` (PK), `dealname`, `amount`, `dealstage`, `pipeline`, `dealtype`, `closedate`, `createdate`, `hs_lastmodifieddate`, `hubspot_owner_id`, `description`, `hs_object_id`, `archived`, `raw_properties`, and metadata `_extracted_at`, `_scan_id`, `_tenant_id`, `_source_service`, `_page_number`.

Full schema (types, indexes, multi-tenant strategy): see [`docs/DATABASE-DESIGN-DOCS.md`](docs/DATABASE-DESIGN-DOCS.md).

### Verify extraction in PostgreSQL

```bash
docker exec -it hubspot_deals_postgres_dev \
  psql -U postgres -d hubspot_deals_data_dev \
  -c "SELECT id, dealname, amount, dealstage FROM hubspot_deals_<hubId>.hubspot_deals ORDER BY amount;"
```

---

## Checkpointing

The DLT resource saves checkpoints (cursor + records processed) periodically, on pause/cancel, on completion, and on error. A paused scan persists its cursor; on the next run the extraction service loads the latest checkpoint into `resume_from` to continue where it left off. The service is restart-safe — extracted data persists across container restarts.

---

## Documentation

- [`docs/INTEGRATION-DOCS.md`](docs/INTEGRATION-DOCS.md) — HubSpot CRM v3 deals API integration (endpoints, auth, pagination, rate limits).
- [`docs/DATABASE-DESIGN-DOCS.md`](docs/DATABASE-DESIGN-DOCS.md) — PostgreSQL schema, type mapping, indexes, multi-tenant isolation.
- [`docs/APi-DOCS.md`](docs/APi-DOCS.md) — this service's REST API reference.

---

## Troubleshooting

| Symptom                          | Likely cause / fix                                             |
|----------------------------------|---------------------------------------------------------------|
| Scan `start` returns `400`       | Request body invalid, or `type` not `["deal"]`.               |
| Scan status `failed`, `401`      | Bad/expired token in the request.                             |
| Scan status `failed`, `403`      | Private app missing `crm.objects.deals.read` scope.           |
| `/health` 404s                   | Use `/api/health` (all routes are under `/api`).              |
| Results "table not found"        | Pass `?tableName=hubspot_deals`.                              |
| Inspect errors                   | `docker compose logs hubspot_deals_service_dev --tail=100`    |

---

## License
> Built on the DLT Generator template from: https://github.com/Glynac-AI/Backend-Tools-and-assessment and Customized for HubSpot Deals.
Provided as part of a backend assessment. See repository for details.
