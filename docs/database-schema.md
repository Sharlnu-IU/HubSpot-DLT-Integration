# 🗄️ HubSpot Deals ETL – Database Schema Design

This document describes the PostgreSQL schema used by the `hubspot_deals` service. It has two layers:

1. **`scan_jobs`** — the framework-provided control table that tracks each extraction job's lifecycle (provided by the DLT template; documented here for completeness).
2. **`hubspot_deals`** — the deal data table that the DLT pipeline materializes from extracted + transformed HubSpot deal records.

> **How data actually lands:** the service uses [DLT](https://dlthub.com/) to load records. The DLT resource is named `hubspot_deals` (`@dlt.resource(name="hubspot_deals", primary_key="id")`), so DLT creates/maintains a table `hubspot_deals` inside the configured schema (`DB_SCHEMA=hubspot_deals`). DLT also adds its own bookkeeping columns (`_dlt_load_id`, `_dlt_id`). The design below is the **target shape** we produce by flattening and type-converting each deal in `data_source.py` before yielding it, so DLT lands a clean, typed table instead of nested `properties__*` columns.

---

## 📋 Overview

| Table          | Purpose                                                        | Managed by            |
|----------------|---------------------------------------------------------------|-----------------------|
| `scan_jobs`    | Job lifecycle, status, progress, config, tenant, error detail | SQLAlchemy (template) |
| `hubspot_deals`| Extracted deal records with ETL metadata                      | DLT pipeline          |

Relationship: one `scan_jobs` row (a single extraction run) produces many `hubspot_deals` rows. They are linked logically by `scan_id` (`scan_jobs.scan_id` ↔ `hubspot_deals._scan_id`) and by tenant (`scan_jobs.organization_id` ↔ `hubspot_deals._tenant_id`).

---

## 🏗️ Table Schemas

### 1. `scan_jobs` (control table — provided by the template)

**Purpose**: Core scan job management and status tracking.

| Column           | Type      | Constraints              | Description                                              |
|------------------|-----------|--------------------------|----------------------------------------------------------|
| `id`             | VARCHAR   | PRIMARY KEY              | Internal UUID                                            |
| `scan_id`        | VARCHAR   | UNIQUE, NOT NULL, INDEX  | External scan identifier                                |
| `status`         | VARCHAR   | NOT NULL, INDEX          | `pending`, `running`, `completed`, `failed`, `cancelled`|
| `scan_type`      | VARCHAR   | NOT NULL                 | Type of scan (`deal`)                                   |
| `config`         | JSONB     | NOT NULL                 | Scan configuration and parameters                       |
| `organization_id`| VARCHAR   | NULLABLE, INDEX          | Tenant identifier (HubSpot Hub/Portal ID)               |
| `error_message`  | TEXT      | NULLABLE                 | Error details if scan failed                            |
| `started_at`     | TIMESTAMP | NULLABLE                 | Execution start                                         |
| `completed_at`   | TIMESTAMP | NULLABLE                 | Execution end                                           |
| `total_items`    | INTEGER   | DEFAULT 0                | Total deals to process                                  |
| `processed_items`| INTEGER   | DEFAULT 0                | Deals successfully processed                            |
| `failed_items`   | INTEGER   | DEFAULT 0                | Deals that failed processing                            |
| `success_rate`   | VARCHAR   | NULLABLE                 | Calculated success percentage                           |
| `batch_size`     | INTEGER   | DEFAULT 50               | Processing batch size                                   |
| `created_at`     | TIMESTAMP | NOT NULL                 | Record creation timestamp                               |
| `updated_at`     | TIMESTAMP | NOT NULL                 | Record last update timestamp                            |

This table is created by the template's SQLAlchemy models; no changes are required for deals beyond setting `scan_type = 'deal'`.

---

### 2. `hubspot_deals` (data table — customized for this service)

**Purpose**: Store each extracted HubSpot deal, one row per deal per scan, with ETL metadata for lineage and multi-tenant isolation.

| Column                 | PostgreSQL Type   | Constraints                     | Source (HubSpot)                         | Description                                    |
|------------------------|-------------------|---------------------------------|------------------------------------------|------------------------------------------------|
| `id`                   | VARCHAR           | PRIMARY KEY                     | `id`                                     | HubSpot deal record id (DLT primary key)       |
| `dealname`             | TEXT              | NULLABLE                        | `properties.dealname`                    | Deal name/title                                |
| `amount`               | NUMERIC(15,2)     | NULLABLE                        | `properties.amount`                      | Deal value (converted from string)             |
| `dealstage`            | VARCHAR(100)      | NULLABLE, INDEX                 | `properties.dealstage`                   | Pipeline stage (internal id)                   |
| `pipeline`             | VARCHAR(100)      | NULLABLE                        | `properties.pipeline`                    | Pipeline id (`default`, etc.)                  |
| `dealtype`             | VARCHAR(100)      | NULLABLE                        | `properties.dealtype`                    | `newbusiness`, `existingbusiness`, …           |
| `closedate`            | TIMESTAMPTZ       | NULLABLE, INDEX                 | `properties.closedate`                   | Expected/actual close date                     |
| `createdate`           | TIMESTAMPTZ       | NULLABLE                        | `properties.createdate`                  | Deal creation date (HubSpot)                   |
| `hs_lastmodifieddate`  | TIMESTAMPTZ       | NULLABLE                        | `properties.hs_lastmodifieddate`         | Last modified (HubSpot)                         |
| `hubspot_owner_id`     | VARCHAR(50)       | NULLABLE                        | `properties.hubspot_owner_id`            | Owner (HubSpot user id)                        |
| `description`          | TEXT              | NULLABLE                        | `properties.description`                 | Free-text description                          |
| `hs_object_id`         | VARCHAR(50)       | NULLABLE                        | `properties.hs_object_id`                | HubSpot internal object id (mirrors `id`)      |
| `archived`             | BOOLEAN           | DEFAULT FALSE                   | `archived`                               | Whether the deal is archived                   |
| `hs_created_at`        | TIMESTAMPTZ       | NULLABLE                        | `createdAt` (top-level)                  | Record createdAt from API envelope             |
| `hs_updated_at`        | TIMESTAMPTZ       | NULLABLE                        | `updatedAt` (top-level)                  | Record updatedAt from API envelope             |
| `raw_properties`       | JSONB             | NULLABLE                        | `properties` (whole object)              | Full raw property map (fidelity/audit)         |
| `_extracted_at`        | TIMESTAMPTZ       | NOT NULL                        | ETL                                      | When this row was extracted                    |
| `_scan_id`             | VARCHAR           | NOT NULL, INDEX                 | ETL                                      | Scan that produced this row                    |
| `_tenant_id`           | VARCHAR           | NOT NULL, INDEX                 | ETL (from `organizationId`)              | Tenant = HubSpot Hub/Portal ID                 |
| `_source_service`      | VARCHAR(50)       | NOT NULL                        | ETL                                      | Constant `hubspot_deals`                        |
| `_page_number`         | INTEGER           | NULLABLE                        | ETL                                      | API page the record came from                  |

> **Note on `_tenant_id`:** the template's data source stamps `_organization_id`. In `data_source.py` (Task 3.3) we also emit `_tenant_id` (same value) so the required ETL metadata field name is present. Keep both if you like, or standardize on `_tenant_id`.

**CREATE TABLE:**
```sql
CREATE SCHEMA IF NOT EXISTS hubspot_deals;

CREATE TABLE IF NOT EXISTS hubspot_deals.hubspot_deals (
    id                   VARCHAR       PRIMARY KEY,
    dealname             TEXT,
    amount               NUMERIC(15,2),
    dealstage            VARCHAR(100),
    pipeline             VARCHAR(100),
    dealtype             VARCHAR(100),
    closedate            TIMESTAMPTZ,
    createdate           TIMESTAMPTZ,
    hs_lastmodifieddate  TIMESTAMPTZ,
    hubspot_owner_id     VARCHAR(50),
    description          TEXT,
    hs_object_id         VARCHAR(50),
    archived             BOOLEAN       DEFAULT FALSE,
    hs_created_at        TIMESTAMPTZ,
    hs_updated_at        TIMESTAMPTZ,
    raw_properties       JSONB,
    _extracted_at        TIMESTAMPTZ   NOT NULL,
    _scan_id             VARCHAR       NOT NULL,
    _tenant_id           VARCHAR       NOT NULL,
    _source_service      VARCHAR(50)   NOT NULL DEFAULT 'hubspot_deals',
    _page_number         INTEGER
);
```

> **DLT reality check:** DLT will create this table automatically from the shape of the yielded records and will add `_dlt_load_id` and `_dlt_id` columns. The `CREATE TABLE` above documents the intended schema; you do not have to run it by hand. If you want DLT to match these exact types, yield already-typed Python values (e.g., `Decimal`/`float` for `amount`, `datetime` for dates) from the transform in Task 3.3.

---

## 🔁 HubSpot → PostgreSQL Type Mapping

HubSpot's v3 objects API returns **all property values as JSON strings**. The transform is responsible for casting them.

| HubSpot property / field           | HubSpot JSON form            | PostgreSQL type | Conversion in `data_source.py`                                   |
|------------------------------------|------------------------------|-----------------|-----------------------------------------------------------------|
| `dealname`, `description`          | string                       | TEXT            | pass through                                                     |
| `dealstage`, `pipeline`, `dealtype`| string (enum value)          | VARCHAR         | pass through                                                     |
| `amount`                           | numeric string (`"25000"`)   | NUMERIC(15,2)   | `Decimal(value)` (guard empty string → `NULL`)                  |
| `closedate`, `createdate`, `hs_lastmodifieddate` | ISO-8601 string, or epoch ms | TIMESTAMPTZ | parse ISO 8601; if all-digits, treat as epoch **milliseconds**  |
| `hubspot_owner_id`, `hs_object_id` | numeric string               | VARCHAR         | keep as string (ids can exceed int range / have leading zeros)  |
| `id` (top-level)                   | string                       | VARCHAR         | primary key, keep as string                                     |
| `archived` (top-level)             | boolean                      | BOOLEAN         | pass through                                                     |
| `createdAt` / `updatedAt`          | ISO-8601 string              | TIMESTAMPTZ     | parse ISO 8601                                                   |
| `properties` (whole object)        | object                       | JSONB           | store raw for audit                                             |

**Date handling caveat:** most deal timestamps from the v3 objects API arrive as ISO-8601 (`2026-02-15T00:00:00Z`), but some HubSpot date properties historically return **epoch milliseconds**. The transform should handle both: if the value is all digits, divide by 1000 and treat as a UNIX timestamp; otherwise parse as ISO 8601. Empty strings become `NULL`.

---

## 🧭 Multi-Tenant Data Isolation

A "tenant" is a HubSpot portal, identified by its **Hub ID** (passed as `organizationId` in the scan request). Two supported strategies:

### Strategy A — Shared table + `_tenant_id` column (used for this test) ✅
- All tenants share `hubspot_deals.hubspot_deals`.
- Every row carries `_tenant_id`; all reads filter on it.
- Simpler to operate; relies on disciplined query filtering and composite indexes.

```sql
-- Always scope reads by tenant
SELECT * FROM hubspot_deals.hubspot_deals WHERE _tenant_id = :hub_id;
```

### Strategy B — Schema-per-tenant (production option)
- Each portal gets its own schema, e.g. `hubspot_deals_<hubId>`, with an identical table.
- Strong isolation; heavier to manage. This mirrors the pattern in the repo's tickets reference guide (`hubspot_tickets_portalX`).

> **Recommendation:** use Strategy A for the assessment (single schema, `_tenant_id` filtering) and note Strategy B as the production hardening path.

---

## 🚀 Indexes (Performance)

Designed around the task's required access patterns — **tenant, dates, and stages** — plus scan lineage.

```sql
-- Tenant isolation (every query filters by tenant)
CREATE INDEX IF NOT EXISTS idx_deals_tenant
    ON hubspot_deals.hubspot_deals (_tenant_id);

-- Tenant + stage (pipeline analytics: deals by stage within a tenant)
CREATE INDEX IF NOT EXISTS idx_deals_tenant_stage
    ON hubspot_deals.hubspot_deals (_tenant_id, dealstage);

-- Date range queries (reporting by close date within a tenant)
CREATE INDEX IF NOT EXISTS idx_deals_tenant_closedate
    ON hubspot_deals.hubspot_deals (_tenant_id, closedate);

-- Lineage: fetch all rows from a given scan
CREATE INDEX IF NOT EXISTS idx_deals_scan
    ON hubspot_deals.hubspot_deals (_scan_id);

-- Extraction time (incremental / recency queries)
CREATE INDEX IF NOT EXISTS idx_deals_extracted_at
    ON hubspot_deals.hubspot_deals (_extracted_at);
```

Control-table indexes (already provided by the template):
```sql
CREATE INDEX idx_scan_status_created ON scan_jobs (status, created_at);
CREATE INDEX idx_scan_id_status      ON scan_jobs (scan_id, status);
CREATE INDEX idx_scan_org_status     ON scan_jobs (organization_id, status);
```

---

## 📊 Common Queries

```sql
-- All deals from one scan (verification for the 5-deal test)
SELECT id, dealname, amount, dealstage, closedate
FROM hubspot_deals.hubspot_deals
WHERE _scan_id = :scan_id
ORDER BY amount DESC;

-- Deals by stage for a tenant
SELECT dealstage, COUNT(*) AS deals, SUM(amount) AS pipeline_value
FROM hubspot_deals.hubspot_deals
WHERE _tenant_id = :hub_id
GROUP BY dealstage
ORDER BY pipeline_value DESC;

-- Deals closing in a date window for a tenant
SELECT id, dealname, amount, closedate
FROM hubspot_deals.hubspot_deals
WHERE _tenant_id = :hub_id
  AND closedate BETWEEN :from_ts AND :to_ts
ORDER BY closedate;

-- Row count check for the extraction (should be 5 for the test)
SELECT COUNT(*) FROM hubspot_deals.hubspot_deals WHERE _scan_id = :scan_id;
```

---

## 🛡️ Data Integrity

```sql
-- Non-negative amounts
ALTER TABLE hubspot_deals.hubspot_deals
    ADD CONSTRAINT chk_amount_nonneg CHECK (amount IS NULL OR amount >= 0);

-- Valid scan_jobs status values
ALTER TABLE scan_jobs
    ADD CONSTRAINT chk_valid_status
    CHECK (status IN ('pending','running','completed','failed','cancelled'));
```

> With DLT's default `write_disposition="replace"`, each run truncates and reloads the resource table, so uniqueness of `id` is naturally maintained within a load. If you switch to `merge`, set `primary_key="id"` (already set) so DLT upserts on the HubSpot deal id.

---

## 📈 Notes & Best Practices

1. **Type at the source.** Do conversions (amount → numeric, dates → timestamp) in `data_source.py` so DLT infers correct column types — don't rely on post-load casting.
2. **Keep `raw_properties`.** Storing the untouched property map is cheap insurance for auditing and for adding columns later without re-extracting.
3. **Always filter by `_tenant_id`.** Even in the single-schema design, treat tenant scoping as mandatory in every read.
4. **`write_disposition`.** `replace` is fine for the test (full reloads of a small deal set). Use `merge` + `primary_key="id"` for incremental production loads.

---

**Database Schema Version**: 1.0
**Service**: `hubspot_deals`
**Target Engine**: PostgreSQL 14+ (loaded via DLT `dlt[postgres]`)
