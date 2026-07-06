# HubSpot Deals ETL – Service API Documentation

## 📋 Table of Contents
1. [Overview](#overview)
2. [Authentication](#authentication)
3. [Base URLs](#base-urls)
4. [Common Response Formats](#common-response-formats)
5. [API Endpoints](#api-endpoints)
6. [Health & Stats Endpoints](#health--stats-endpoints)
7. [Error Handling](#error-handling)
8. [Examples](#examples)
9. [Rate Limiting](#rate-limiting)
10. [Changelog](#changelog)

## 🔍 Overview

The `hubspot_deals` service is an asynchronous data-extraction API. A client starts a **scan** (an extraction job) for HubSpot deals; the service runs it in the background using a DLT pipeline, loads the results into PostgreSQL, and exposes endpoints to poll status, list the resulting tables, and page through the extracted records.

### API Version
- **Version**: 1.0.0
- **Base Path**: `/api`  *(note: `/api`, not `/api/v1`)*
- **Content Type**: `application/json`
- **Documentation**: Interactive Swagger UI at `/docs`

### Key Features
- Asynchronous scan lifecycle (`start` → poll `status` → read `result`)
- Cursor-based extraction from HubSpot with checkpoint/resume support
- Paginated result retrieval with table selection
- Multi-tenant scoping via `organizationId` (HubSpot Hub/Portal ID)

## 🔐 Authentication

Two distinct tokens are involved — don't confuse them:

- **HubSpot access token** (a private-app token, `pat-na1-...`) is supplied **inside the scan request body** at `config.auth.accessToken`. The service uses it to call HubSpot on your behalf. It is required and must be at least 10 characters.
- The service's own endpoints do **not** require a separate API key in this template (they are unauthenticated at the HTTP layer for local/dev use). If deployed, front them with your own auth layer.

## 🌐 Base URLs

| Environment | Base URL                       | Swagger UI                  |
|-------------|--------------------------------|-----------------------------|
| Development | `http://localhost:5200/api`    | `http://localhost:5200/docs`|
| Staging     | `http://localhost:5201/api`    | `http://localhost:5201/docs`|
| Production  | `http://localhost:5202/api`    | `http://localhost:5202/docs`|

> All endpoint paths below are relative to the base path `/api`. For example, `POST /scan/start` is `http://localhost:5200/api/scan/start`.

## 📦 Common Response Formats

**Success (envelope):**
```json
{ "success": true, "data": { /* endpoint-specific */ } }
```

**Accepted (async start):**
```json
{ "success": true, "message": "Scan initialization accepted and is now processing in the background." }
```

**Error:**
```json
{ "success": false, "message": "Human-readable message", "error": "Error detail", "validation_errors": { } }
```

| Status | Meaning                                                             |
|--------|--------------------------------------------------------------------|
| 200    | OK – data returned                                                 |
| 202    | Accepted – scan queued for background processing                   |
| 400    | Bad request – validation failed / job not in a valid state         |
| 404    | Not found – no scan with that id / no results                      |
| 409    | Conflict – a scan with that `scanId` already exists                |
| 500    | Internal server error                                              |

## 🌐 API Endpoints

### 1. Start a Deal Extraction — `POST /scan/start`

Starts a new asynchronous deal extraction. The request body is wrapped in a top-level `config` object.

**Request body:**
```json
{
  "config": {
    "scanId": "hubspot-deals-scan-2026-001",
    "organizationId": "24357890",
    "type": ["deal"],
    "auth": {
      "accessToken": "pat-na1-xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
    },
    "filters": {
      "properties": [
        "dealname", "amount", "dealstage", "pipeline",
        "closedate", "createdate", "hs_lastmodifieddate",
        "hubspot_owner_id", "dealtype", "description"
      ],
      "includeArchived": false,
      "dateRange": { "startDate": "2026-01-01", "endDate": "2026-12-31" }
    }
  }
}
```

**Field rules:**

| Field                     | Required | Rules                                                                 |
|---------------------------|----------|-----------------------------------------------------------------------|
| `config.scanId`           | yes      | 1–255 chars, `^[a-zA-Z0-9_-]+$`; must be unique (else `409`)           |
| `config.organizationId`   | yes      | 1–255 chars; the HubSpot Hub/Portal ID (tenant)                       |
| `config.type`             | yes      | non-empty list; `["deal"]` for this service                          |
| `config.auth.accessToken` | yes      | ≥ 10 chars; HubSpot private-app token                                 |
| `config.filters.properties`| no      | list of deal properties to extract                                    |
| `config.filters.includeArchived` | no | boolean, default `false`                                            |
| `config.filters.dateRange`| no       | `startDate`/`endDate` as `YYYY-MM-DD`; start must be ≤ end            |

> **⚙️ Implementation note:** the generated template validates `type` as `OneOf(['user'])` in `api/schemas.py` (and the Swagger example shows `['user']`). Because this service extracts deals, the validation must accept `"deal"`. Update `ScanConfigSchema.type` to `validate.OneOf(['deal'])` and the Swagger example accordingly (done in Phase 3).

**Responses:**
- `202 Accepted` → `{ "success": true, "message": "Scan initialization accepted..." }`
- `400` → validation failed (includes `validation_errors`)
- `409` → a scan with that `scanId` already exists
- `500` → unexpected error

> **📌 Note:** the `202` response does **not** return a job/scan id. Track the job using the `scanId` **you supplied** in the request.

---

### 2. Get Scan Status — `GET /scan/{scan_id}/status`

**Response `200`:**
```json
{
  "success": true,
  "data": {
    "scanId": "hubspot-deals-scan-2026-001",
    "organizationId": "24357890",
    "type": "deal",
    "status": "completed",
    "startTime": "2026-01-06T09:00:00Z",
    "endTime": "2026-01-06T09:00:04Z",
    "recordsExtracted": 5,
    "duration": 4.1,
    "errorMessage": null,
    "checkpointInfo": { "latestCheckpoint": {}, "progress": 100.0 }
  }
}
```
Status values: `pending`, `running`, `completed`, `failed`, `cancelled`, `crashed`, `resuming`.
- `404` if no scan with that id.

---

### 3. List Scans — `GET /scan/list`

**Query params:** `organizationId` (optional filter), `limit` (default 20, max 100), `offset` (default 0).

**Response `200`:**
```json
{
  "success": true,
  "data": {
    "scans": [ { "scanId": "...", "status": "completed", "recordsExtracted": 5 } ],
    "pagination": { "total": 1, "limit": 20, "offset": 0, "hasMore": false, "returned": 1 }
  }
}
```

---

### 4. Scan Statistics — `GET /scan/statistics`

**Query params:** `organizationId` (optional).

**Response `200`:**
```json
{
  "success": true,
  "data": {
    "total_jobs": 3,
    "status_breakdown": { "completed": 2, "failed": 1 },
    "recent_jobs_7_days": 3,
    "total_records_extracted": 15,
    "generated_at": "2026-01-06T09:05:00Z"
  }
}
```

---

### 5. Cancel a Scan — `POST /scan/{scan_id}/cancel`

Cancels a `pending`/`running` scan.
- `200` → `{ "success": true, "message": "..." }`
- `400` → cannot cancel (e.g., already completed/failed)
- `500` → error

---

### 6. Get Available Result Tables — `GET /results/{scan_id}/tables`

Lists the tables produced by a completed scan (use this to discover the exact deals table name).

**Response `200`:**
```json
{
  "success": true,
  "data": {
    "scanId": "hubspot-deals-scan-2026-001",
    "datasetName": "hubspot_deals",
    "tables": [ { "name": "hubspot_deals", "rowCount": 5, "extractedCount": 5 } ],
    "totalTables": 1
  }
}
```
- `404` if scan not found; `400` if scan not completed.

---

### 7. Get Scan Results — `GET /results/{scan_id}/result`

**Query params:**

| Param       | Default  | Notes                                                        |
|-------------|----------|--------------------------------------------------------------|
| `tableName` | `users`  | **Set to `hubspot_deals`** for this service                  |
| `limit`     | `100`    | max `500`                                                    |
| `offset`    | `0`      | ≥ 0                                                          |

> **⚠️ Gotcha:** `tableName` defaults to `users` (a template leftover). If you omit it you'll get "table not found." Always pass `?tableName=hubspot_deals` (or the name returned by `/results/{scan_id}/tables`).

**Response `200`:**
```json
{
  "success": true,
  "data": {
    "scanId": "hubspot-deals-scan-2026-001",
    "tableName": "hubspot_deals",
    "records": [
      { "id": "14795354663", "dealname": "Acme Corp – Starter Package", "amount": 5000, "dealstage": "qualifiedtobuy" }
    ],
    "pagination": { "total": 5, "limit": 100, "offset": 0, "hasMore": false, "returned": 5 },
    "columns": ["id", "dealname", "amount", "dealstage", "..."]
  }
}
```
- `404` scan not found; `400` scan not completed or invalid params.

---

### 8. Remove a Scan — `DELETE /scan/{scan_id}/remove`

Deletes a scan and its stored data.
- `200` → `{ "success": true, "message": "..." }`
- `404` → scan not found
- `400` → scan is still `running`/`pending` (cancel it first)

---

### 9. Pipeline Info — `GET /pipeline/info`

Returns DLT pipeline configuration (`pipeline_name`, `destination_type`, `dataset_name`, `is_active`, `supports_checkpoints`, …). Response `200` in the standard `{ "success": true, "data": { ... } }` envelope.

---

### 10. Maintenance (optional)

- `POST /maintenance/cleanup` — body `{ "daysOld": 7 }` (1–365). Removes scans older than N days.
- `POST /maintenance/detect-crashed?timeoutMinutes=30` — marks stalled jobs as crashed.

## 🩺 Health & Stats Endpoints

> These live under the same `/api` prefix.

### `GET /api/health`
```json
{
  "status": "healthy",
  "timestamp": "2026-01-06T09:00:00Z",
  "service": "hubspot_deals",
  "pipeline": { "pipeline_name": "hubspot_deals_pipeline_dev", "is_active": true }
}
```
Returns `500` with `"status": "unhealthy"` if the pipeline/DB check fails.

> **⚠️ Path note:** the task's quick check uses `curl http://localhost:5200/health`, but because the Flask-RESTX API is mounted under `/api`, the health route is served at **`/api/health`**. Confirm the exact path in the Swagger UI (`/docs`) after the service starts.

### `GET /api/stats`
Returns service statistics in the standard success envelope.

## ⚠️ Error Handling

All errors use the standard error envelope. Validation failures (`400`) include a `validation_errors` object keyed by field. Examples:

```json
{ "success": false, "message": "Configuration validation failed: {...}", "error": "...", "validation_errors": { "config": { "auth": { "accessToken": ["Access token is required"] } } } }
```
```json
{ "success": false, "message": "A scan with ID 'hubspot-deals-scan-2026-001' already exists", "error": "..." }
```

## 🧪 Examples

**Start a deal extraction (PowerShell / curl):**
```bash
curl -X POST "http://localhost:5200/api/scan/start" \
  -H "Content-Type: application/json" \
  -d '{
    "config": {
      "scanId": "hubspot-deals-scan-2026-001",
      "organizationId": "24357890",
      "type": ["deal"],
      "auth": { "accessToken": "pat-na1-xxxx" },
      "filters": { "properties": ["dealname","amount","dealstage","pipeline","closedate"] }
    }
  }'
```

**Poll status:**
```bash
curl "http://localhost:5200/api/scan/hubspot-deals-scan-2026-001/status"
```

**Discover tables, then read results:**
```bash
curl "http://localhost:5200/api/results/hubspot-deals-scan-2026-001/tables"
curl "http://localhost:5200/api/results/hubspot-deals-scan-2026-001/result?tableName=hubspot_deals&limit=100"
```

**Clean up:**
```bash
curl -X DELETE "http://localhost:5200/api/scan/hubspot-deals-scan-2026-001/remove"
```

## ⏱️ Rate Limiting

The service itself does not impose HTTP rate limits in this template. The **upstream HubSpot** rate limit applies during extraction (≈150 requests / 10s on Professional/Enterprise; lower on Free/Starter). The extraction layer honors HubSpot `429` + `Retry-After` and backs off (see the integration doc). For 5 test deals this is a single upstream request.

## 📝 Changelog

| Version | Date       | Notes                                                        |
|---------|------------|--------------------------------------------------------------|
| 1.0.0   | 2026-01-06 | Initial deals extraction API (adapted from the DLT template) |
