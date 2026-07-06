# 📋 HubSpot Deals ETL – Integration with HubSpot CRM API

This document explains the HubSpot CRM REST API endpoints required by the `hubspot_deals` service to extract **deal** data from HubSpot portals (accounts).

---

## 📋 Overview

The `hubspot_deals` service integrates with the HubSpot CRM v3 REST API to extract deal information. Below are the required and optional endpoints:

### ✅ **Required Endpoint (Essential)**
| **API Endpoint**            | **Purpose**                    | **Version** | **Required Permissions**   | **Usage**    |
|-----------------------------|--------------------------------|-------------|----------------------------|--------------|
| `/crm/v3/objects/deals`     | List and page through deals    | v3          | `crm.objects.deals.read`   | **Required** |

### 🔧 **Optional Endpoints (Advanced Features)**
| **API Endpoint**                              | **Purpose**                                   | **Version** | **Required Permissions**       | **Usage** |
|-----------------------------------------------|-----------------------------------------------|-------------|--------------------------------|-----------|
| `/crm/v3/objects/deals/{dealId}`              | Get a single deal's full detail               | v3          | `crm.objects.deals.read`       | Optional  |
| `/crm/v3/properties/deals`                    | List all available deal property definitions  | v3          | `crm.schemas.deals.read`       | Optional  |
| `/crm/v3/objects/deals/search`                | Filter deals by criteria (stage, amount, etc.)| v3          | `crm.objects.deals.read`       | Optional  |
| `/crm/v4/objects/deals/{dealId}/associations` | Get associated contacts / companies           | v4          | `crm.objects.contacts.read`    | Optional  |

### 🎯 **Recommendation**
**Start with only the required endpoint.** The `/crm/v3/objects/deals` endpoint (with the `properties` query parameter) returns all essential deal data needed for basic deal extraction. Add the optional endpoints only if you need associations or dynamic property discovery.

---

## 🔐 Authentication Requirements

### **Private App Access Token (Bearer) Authentication**
HubSpot private apps authenticate with a static access token passed as a Bearer token. There is no OAuth refresh flow for private apps.

```http
Authorization: Bearer pat-na1-xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx
Content-Type: application/json
```

- **Base URL:** `https://api.hubapi.com`
- **Token source:** Passed in the extraction request body (`config.auth.accessToken`), **not** stored in the environment.

### **Required Scopes**
- **`crm.objects.deals.read`**: Read deal records (required for all extraction).
- **`crm.schemas.deals.read`**: Read deal property/schema definitions (only if using `/crm/v3/properties/deals`).
- **`crm.objects.contacts.read` / `crm.objects.companies.read`**: Only if extracting deal associations.

---

## 🌐 HubSpot API Endpoints

### 🎯 **PRIMARY ENDPOINT (Required for Basic Deal Extraction)**

### 1. **List Deals** – `/crm/v3/objects/deals` ✅ **REQUIRED**

**Purpose**: Get a paginated list of all deals — **THIS IS ALL YOU NEED FOR BASIC DEAL EXTRACTION**

**Method**: `GET`

**URL**: `https://api.hubapi.com/crm/v3/objects/deals`

**Query Parameters**:

| Parameter    | Type    | Description                                                                 | Example                          |
|--------------|---------|-----------------------------------------------------------------------------|----------------------------------|
| `limit`      | integer | Number of records per page. **Max 100.** Default 10.                        | `limit=100`                      |
| `after`      | string  | Opaque paging cursor from `paging.next.after` of the previous response.     | `after=NTI1Cg%3D%3D`             |
| `properties` | string  | Comma-separated (or repeated) list of properties to return.                 | `properties=dealname,amount`     |
| `archived`   | boolean | Whether to return only archived (`true`) or active (`false`) records.       | `archived=false`                 |

**Request Example**:
```http
GET https://api.hubapi.com/crm/v3/objects/deals?limit=100&archived=false&properties=dealname,amount,dealstage,pipeline,closedate,createdate,hs_lastmodifieddate,hubspot_owner_id,dealtype,description
Authorization: Bearer pat-na1-xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx
Content-Type: application/json
```

**Response Structure** (contains ALL essential deal data):
```json
{
  "results": [
    {
      "id": "14795354663",
      "properties": {
        "amount": "5000",
        "closedate": "2026-02-15T00:00:00Z",
        "createdate": "2026-01-05T10:12:33.123Z",
        "dealname": "Acme Corp – Starter Package",
        "dealstage": "qualifiedtobuy",
        "dealtype": "newbusiness",
        "description": "Initial 5K starter deal",
        "hs_lastmodifieddate": "2026-01-06T09:00:00.000Z",
        "hs_object_id": "14795354663",
        "hubspot_owner_id": "910901",
        "pipeline": "default"
      },
      "createdAt": "2026-01-05T10:12:33.123Z",
      "updatedAt": "2026-01-06T09:00:00.000Z",
      "archived": false
    },
    {
      "id": "14795354799",
      "properties": {
        "amount": "25000",
        "closedate": "2026-03-01T00:00:00Z",
        "createdate": "2026-01-05T11:20:00.000Z",
        "dealname": "Globex – Growth Plan",
        "dealstage": "presentationscheduled",
        "dealtype": "newbusiness",
        "description": "25K growth deal, demo scheduled",
        "hs_lastmodifieddate": "2026-01-06T09:30:00.000Z",
        "hs_object_id": "14795354799",
        "hubspot_owner_id": "910901",
        "pipeline": "default"
      },
      "createdAt": "2026-01-05T11:20:00.000Z",
      "updatedAt": "2026-01-06T09:30:00.000Z",
      "archived": false
    }
  ],
  "paging": {
    "next": {
      "after": "NTI1Cg%3D%3D",
      "link": "https://api.hubapi.com/crm/v3/objects/deals?limit=100&after=NTI1Cg%3D%3D"
    }
  }
}
```

**✅ This endpoint provides ALL the default deal fields:**
- `id` (HubSpot record id, also mirrored in `properties.hs_object_id`)
- `properties` object containing `dealname`, `amount`, `dealstage`, `pipeline`, `closedate`, `dealtype`, `description`, `hubspot_owner_id`
- Top-level `createdAt`, `updatedAt`, and `archived` metadata
- `paging.next.after` cursor for retrieving the next page

> **⚠️ Important:** If you do **not** pass the `properties` parameter, HubSpot returns only a small default set (`dealname`, `amount`, `dealstage`, `pipeline`, `closedate`, `createdate`, `hs_lastmodifieddate`, `hs_object_id`). Always request the exact properties you intend to store.

**Available Deal Properties (commonly extracted):**

| Property                | Type          | Description                                    |
|-------------------------|---------------|------------------------------------------------|
| `dealname`              | string        | Deal name/title                                |
| `amount`                | number        | Deal value (portal currency)                   |
| `dealstage`             | enumeration   | Current pipeline stage (internal id)           |
| `pipeline`              | enumeration   | Pipeline the deal belongs to (`default`, etc.) |
| `dealtype`              | enumeration   | `newbusiness`, `existingbusiness`, etc.        |
| `closedate`            | datetime      | Expected/actual close date (ISO 8601)          |
| `createdate`            | datetime      | Record creation timestamp                      |
| `hs_lastmodifieddate`   | datetime      | Last modification timestamp                     |
| `hs_object_id`          | number        | HubSpot internal record id                     |
| `hubspot_owner_id`      | number/string | Owner (HubSpot user id)                         |
| `description`           | string        | Free-text deal description                      |

**Rate Limit**: See the Performance section below (HubSpot private apps: ~150 requests / 10 seconds on Professional/Enterprise).

---

## 🔧 **OPTIONAL ENDPOINTS (Advanced Features Only)**

> **⚠️ Note**: These endpoints are NOT required for the 5-deal extraction test. Only implement if you need per-deal detail, dynamic property discovery, filtered search, or associations.

### 2. **Get Deal Details** – `/crm/v3/objects/deals/{dealId}` 🔧 **OPTIONAL**

**Purpose**: Get full detail for a single deal (useful for spot-checking / verification).

**Method**: `GET`

**URL**: `https://api.hubapi.com/crm/v3/objects/deals/{dealId}?properties=dealname,amount,dealstage`

**Request Example**:
```http
GET https://api.hubapi.com/crm/v3/objects/deals/14795354663?properties=dealname,amount,dealstage,pipeline,closedate
Authorization: Bearer pat-na1-xxxxxxxx...
Content-Type: application/json
```

**Response Structure**:
```json
{
  "id": "14795354663",
  "properties": {
    "amount": "5000",
    "dealname": "Acme Corp – Starter Package",
    "dealstage": "qualifiedtobuy",
    "pipeline": "default",
    "closedate": "2026-02-15T00:00:00Z"
  },
  "createdAt": "2026-01-05T10:12:33.123Z",
  "updatedAt": "2026-01-06T09:00:00.000Z",
  "archived": false
}
```

---

### 3. **List Deal Properties** – `/crm/v3/properties/deals` 🔧 **OPTIONAL**

**Purpose**: Discover every available deal property and its definition (type, label, options). Use this to build the `properties` request list dynamically instead of hard-coding it.

**Method**: `GET`

**URL**: `https://api.hubapi.com/crm/v3/properties/deals`

**Response Structure** (truncated):
```json
{
  "results": [
    {
      "name": "dealstage",
      "label": "Deal Stage",
      "type": "enumeration",
      "fieldType": "select",
      "options": [
        { "label": "Qualified to buy", "value": "qualifiedtobuy" },
        { "label": "Presentation scheduled", "value": "presentationscheduled" },
        { "label": "Closed won", "value": "closedwon" },
        { "label": "Closed lost", "value": "closedlost" }
      ]
    }
  ]
}
```

---

### 4. **Search Deals** – `/crm/v3/objects/deals/search` 🔧 **OPTIONAL**

**Purpose**: Retrieve deals matching filter criteria (e.g., `amount > 25000`, or a specific `dealstage`).

**Method**: `POST`

**Request Body Example**:
```json
{
  "filterGroups": [
    { "filters": [ { "propertyName": "dealstage", "operator": "EQ", "value": "closedwon" } ] }
  ],
  "properties": ["dealname", "amount", "dealstage"],
  "limit": 100
}
```

> **Note**: The search API paginates with `after` as well, but is capped at **10,000 total results** per query. For larger sets, add date-window filters.

---

### 5. **Get Deal Associations** – `/crm/v4/objects/deals/{dealId}/associations/{toObjectType}` 🔧 **OPTIONAL**

**Purpose**: Get contacts, companies, or line items associated with a deal.

**Method**: `GET`

**URL**: `https://api.hubapi.com/crm/v4/objects/deals/{dealId}/associations/contacts`

---

## 📊 Data Extraction Flow

### 🎯 **SIMPLE FLOW (Recommended – Using Only the Required Endpoint)**

```python
def extract_all_deals_simple(base_url, auth_headers):
    """Extract all deals using only the /crm/v3/objects/deals endpoint."""
    all_deals = []
    after = None
    properties = [
        "dealname", "amount", "dealstage", "pipeline", "closedate",
        "createdate", "hs_lastmodifieddate", "hubspot_owner_id",
        "dealtype", "description",
    ]

    while True:
        params = {
            "limit": 100,
            "archived": "false",
            "properties": ",".join(properties),
        }
        if after:
            params["after"] = after

        response = requests.get(
            f"{base_url}/crm/v3/objects/deals",
            params=params,
            headers=auth_headers,
        )
        response.raise_for_status()
        data = response.json()

        all_deals.extend(data.get("results", []))

        # HubSpot cursor pagination: stop when there is no next cursor
        paging = data.get("paging", {})
        after = paging.get("next", {}).get("after")
        if not after:
            break

    return all_deals

# This gives you ALL essential deal data:
# - id, properties.dealname, properties.amount, properties.dealstage, properties.pipeline
# - properties.closedate, properties.createdate
# - createdAt / updatedAt / archived metadata
```

---

## ⚡ Performance Considerations

### **Rate Limiting**
- **Private App Limit**: Approximately **150 requests per 10 seconds** on Professional/Enterprise (lower — ~100–110 / 10s — on Free/Starter). There is also a daily call cap that varies by subscription and API add-on.
- **429 Handling**: On `429 Too Many Requests`, honor the `Retry-After` header (seconds) and retry with exponential backoff.
- **Best Practice**: Keep page size at `limit=100` to minimize the number of requests. For the 5-deal test, a single page is sufficient.

### **Batch Processing**
- **Recommended Page Size**: `limit=100` (the maximum).
- **Request Interval**: Add a short delay between pages if you approach the burst limit.

### **Error Handling**
```http
# Rate limit exceeded
HTTP/429 Too Many Requests
Retry-After: 10

# Authentication failed (bad/expired token)
HTTP/401 Unauthorized

# Insufficient scopes on the private app
HTTP/403 Forbidden

# Deal not found (single-deal endpoint)
HTTP/404 Not Found
```

---

## 🔒 Security Requirements

### **Private App Scopes**

#### ✅ **Required (Minimum)**
```
- crm.objects.deals.read   (read deal records)
```

#### 🔧 **Optional (Advanced Features)**
```
- crm.schemas.deals.read      (read deal property definitions)
- crm.objects.contacts.read   (deal → contact associations)
- crm.objects.companies.read  (deal → company associations)
```

### **Token Handling**
- The access token is provided per request (`config.auth.accessToken`) and is **never** committed to version control.
- Store it in `.env` locally (git-ignored) and reference it only at request time.

---

## 🧪 Testing API Integration

### **Test Authentication + Deal Listing (single call)**
```bash
curl -X GET \
  "https://api.hubapi.com/crm/v3/objects/deals?limit=5&properties=dealname,amount,dealstage" \
  -H "Authorization: Bearer pat-na1-xxxxxxxx..." \
  -H "Content-Type: application/json"
```
A `200 OK` with a `results` array confirms the token, scope, and endpoint are all working.

### **Test a Single Deal**
```bash
curl -X GET \
  "https://api.hubapi.com/crm/v3/objects/deals/14795354663?properties=dealname,amount,dealstage" \
  -H "Authorization: Bearer pat-na1-xxxxxxxx..."
```

---

## 🚨 Common Issues & Solutions

### **Issue**: 401 Unauthorized
**Solution**: Verify the private app token is copied correctly and not expired. Confirm the `Authorization: Bearer` header format.

### **Issue**: 403 Forbidden
**Solution**: The private app is missing the `crm.objects.deals.read` scope. Add it under the app's **Scopes** tab and regenerate/refresh the token if required.

### **Issue**: 429 Too Many Requests
**Solution**: Back off using the `Retry-After` header and retry. Reduce request frequency; keep `limit=100`.

### **Issue**: Only a few properties returned
**Solution**: Pass the `properties` query parameter explicitly with every property you need — HubSpot returns only a default subset otherwise.

### **Issue**: Missing deals beyond the first page
**Solution**: Implement cursor pagination — read `paging.next.after` and pass it as `after` on the next request; stop when `paging.next` is absent.

---

## 💡 Implementation Recommendations

### 🎯 **Phase 1: Start Simple (Recommended)**
1. Implement only `GET /crm/v3/objects/deals` with explicit `properties` and `limit=100`.
2. Extract core deal fields (`dealname`, `amount`, `dealstage`, `pipeline`, `closedate`).
3. This covers the full 5-deal extraction test.

### 🔧 **Phase 2: Add Advanced Features (If Needed)**
1. Add `/crm/v3/properties/deals` for dynamic property discovery.
2. Add `/crm/v3/objects/deals/search` for filtered extraction.
3. Add `/crm/v4/objects/deals/{dealId}/associations/...` for associated records.

### ⚡ **Performance Tip**
- Simple approach: 1 API call per 100 deals. For 5 test deals, that is a **single request**.

---

## 📞 Support Resources

- **HubSpot Deals API (v3)**: https://developers.hubspot.com/docs/api/crm/deals
- **CRM Object APIs Guide**: https://developers.hubspot.com/docs/guides/crm/using-object-apis
- **Usage Details & Rate Limits**: https://developers.hubspot.com/docs/guides/apps/api-usage/usage-details
- **Private Apps / Access Tokens**: https://developers.hubspot.com/docs/guides/apps/private-apps/overview

> **Versioning note:** HubSpot has introduced date-based API versioning (e.g., `2026-03`). The `/crm/v3/` paths used here remain supported until their end-of-life and are the correct choice for this integration.
