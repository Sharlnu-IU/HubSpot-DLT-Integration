# HubSpot Deals ETL – Test Environment & Credentials

> **This file must NOT contain the access token.** The token lives only in `.env` (git-ignored).
> This document records *what* was set up and *where* the secret is, not the secret itself.

## HubSpot Account

| Item                    | Value                                            |
|-------------------------|--------------------------------------------------|
| **Hub ID (tenant)**     | **246685005**                                    |
| Used as                 | `organizationId` in scan requests → `_tenant_id` |

## Private App

| Item              | Value                                               |
|-------------------|-----------------------------------------------------|
| App name          | DLT Deals Extractor                                 |
| Scopes            | `crm.objects.deals.read`                            |
| Token type        | Private App access token (`pat-na1-...`)            |
| Token location    | `.env` → `HUBSPOT_ACCESS_TOKEN` (git-ignored)       |
| Token committed?  | **No** — verified excluded via `.gitignore`         |

## Test Deals (filled in Task 2.2)

| # | Deal name                       | Amount   | Stage                  | Type             | Close date  | Deal ID      |
|---|---------------------------------|----------|------------------------|------------------|-------------|--------------|
| 1 | Acme Corp – Starter Package     | $5,000   | qualifiedtobuy         | newbusiness      | 07/31/2026  | 334067259120 |
| 2 | Globex – Growth Plan            | $25,000  | presentationscheduled  | newbusiness      | 07/31/2026  | 334065814218 |
| 3 | Initech – Platform License      | $50,000  | closedwon              | existingbusiness | 07/31/2026  | 334070105801 |
| 4 | Umbrella – Enterprise Rollout   | $75,000  | closedlost             | newbusiness      | 07/31/2026  | 334476625633 |
| 5 | Stark Industries – Custom Build | $100,000 | presentationscheduled  | newbusiness      | 07/31/2026  | 334061455081 |


## Verification (filled in Task 3.4)

| Check                                   | Result |
|-----------------------------------------|--------|
| Health endpoint returns healthy         |  Yes   |
| Scan started (202) with scanId          |  Yes   |
| Scan reached `completed`                |  Yes   |
| Rows in `hubspot_deals` table           |  5/ 5  |
| All 5 deal IDs present in DB            |  Yes   |
| Checkpoint resume tested                |  Yes   |
