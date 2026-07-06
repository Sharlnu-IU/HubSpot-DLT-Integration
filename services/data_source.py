import dlt
import json
from typing import Dict, List, Any, Iterator, Optional, Callable
from datetime import datetime, timezone


from .hubspot_api_service import HubSpotDealsAPIService
from loki_logger import get_logger, log_business_event, log_security_event


# --------------------------------------------------------------------------- #
# Transform helpers: HubSpot deal -> flat, typed row matching the DB schema
# --------------------------------------------------------------------------- #

# Deal properties kept as text.
DEAL_STRING_FIELDS = [
    "dealname", "dealstage", "pipeline", "dealtype",
    "description", "hubspot_owner_id", "hs_object_id",
]
# Deal properties converted to numeric.
DEAL_NUMBER_FIELDS = ["amount"]
# Deal properties converted to timestamps.
DEAL_DATE_FIELDS = ["closedate", "createdate", "hs_lastmodifieddate"]


def _to_number(value: Any) -> Optional[float]:
    """HubSpot returns numeric properties as strings; cast to float or None."""
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _to_datetime(value: Any) -> Optional[datetime]:
    """
    Convert a HubSpot date value to a timezone-aware datetime.

    Handles both forms HubSpot uses:
      * ISO-8601 strings (e.g. '2026-02-15T00:00:00Z')
      * epoch milliseconds (all-digit strings)
    Returns None on empty/unparseable values.
    """
    if value in (None, ""):
        return None
    s = str(value).strip()
    try:
        if s.isdigit():  # epoch milliseconds
            return datetime.fromtimestamp(int(s) / 1000.0, tz=timezone.utc)
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except (ValueError, OverflowError):
        return None


def transform_deal(
    record: Dict[str, Any],
    scan_id: str,
    tenant_id: str,
    page_number: int,
) -> Dict[str, Any]:
    """
    Flatten a raw HubSpot deal into a typed row and attach ETL metadata.

    Input shape:  {"id": "...", "properties": {...}, "createdAt": "...",
                   "updatedAt": "...", "archived": false}
    Output: a flat dict whose keys become columns in the `hubspot_deals` table.
    """
    props = record.get("properties", {}) or {}

    row: Dict[str, Any] = {"id": record.get("id")}

    for field in DEAL_STRING_FIELDS:
        row[field] = props.get(field)
    for field in DEAL_NUMBER_FIELDS:
        row[field] = _to_number(props.get(field))
    for field in DEAL_DATE_FIELDS:
        row[field] = _to_datetime(props.get(field))

    # Top-level envelope fields
    row["archived"] = bool(record.get("archived", False))
    row["hs_created_at"] = _to_datetime(record.get("createdAt"))
    row["hs_updated_at"] = _to_datetime(record.get("updatedAt"))

    # Full raw property map kept as a JSON string (single column, no child table)
    row["raw_properties"] = json.dumps(props) if props else None

    # ETL / lineage metadata
    row["_extracted_at"] = datetime.now(timezone.utc)
    row["_scan_id"] = scan_id
    row["_tenant_id"] = tenant_id           # required by the schema (HubSpot Hub/Portal ID)
    row["_organization_id"] = tenant_id     # kept for template compatibility
    row["_source_service"] = "hubspot_deals"
    row["_page_number"] = page_number

    return row


# --------------------------------------------------------------------------- #
# DLT source
# --------------------------------------------------------------------------- #

def create_data_source(
    job_config: Dict[str, Any],
    auth_config: Dict[str, Any],
    filters: Dict[str, Any],
    checkpoint_callback: Optional[Callable] = None,
    check_cancel_callback: Optional[Callable] = None,
    check_pause_callback: Optional[Callable] = None,
    resume_from: Optional[Dict[str, Any]] = None,
):
    """
    Create the DLT source function for HubSpot deals extraction with
    checkpoint / cancel / pause support.
    """
    logger = get_logger(__name__)
    # base_url defaults to https://api.hubapi.com inside the service; the small
    # test delay lets cancel/pause be exercised even on tiny datasets.
    api_service = HubSpotDealsAPIService(
        base_url="https://api.hubapi.com", timeout=30, test_delay_seconds=1
    )

    access_token = auth_config.get("accessToken")
    if not access_token:
        raise ValueError("No access token found in auth configuration")

    organization_id = job_config.get("organizationId")
    if not organization_id:
        raise ValueError("No organization ID found in job configuration")

    # NOTE: do NOT log auth_config — it contains the access token.
    logger.info(
        "Starting HubSpot deals extraction",
        extra={
            "operation": "data_extraction",
            "organization_id": organization_id,
            "has_property_filter": bool(filters.get("properties")),
        },
    )

    @dlt.resource(name="hubspot_deals", write_disposition="replace", primary_key="id")
    def get_main_data() -> Iterator[Dict[str, Any]]:
        """Extract deals from HubSpot with cursor pagination and checkpointing."""

        # ---- Initialize / resume state ----
        if resume_from:
            after = resume_from.get("cursor")
            page_count = resume_from.get("page_number", 0)
            total_records = resume_from.get("records_processed", 0)
            logger.info(
                "Resuming deals extraction",
                extra={
                    "operation": "data_extraction",
                    "page_number": page_count + 1,
                    "total_processed": total_records,
                },
            )
        else:
            after = None
            page_count = 0
            total_records = 0
            logger.info(
                "Starting fresh deals extraction",
                extra={"operation": "data_extraction", "source": "hubspot_deals"},
            )

        # ---- Configuration ----
        checkpoint_interval = 10          # save a checkpoint every N pages
        cancel_check_interval = 1
        pause_check_interval = 1
        job_id = filters.get("scan_id", "unknown")
        requested_properties = filters.get("properties")
        include_archived = filters.get("includeArchived", False)

        while page_count < 1000:  # safety limit
            try:
                # ---- Cancellation check ----
                if page_count % cancel_check_interval == 0:
                    if check_cancel_callback and check_cancel_callback(job_id):
                        logger.info(
                            "Extraction cancelled by user",
                            extra={"operation": "data_extraction", "job_id": job_id,
                                   "page_number": page_count + 1,
                                   "total_processed": total_records},
                        )
                        if checkpoint_callback:
                            try:
                                checkpoint_callback(job_id, {
                                    "phase": "main_data_cancelled",
                                    "records_processed": total_records,
                                    "cursor": after,
                                    "page_number": page_count,
                                    "batch_size": 100,
                                    "checkpoint_data": {
                                        "cancellation_reason": "user_requested",
                                        "cancelled_at_page": page_count,
                                        "service": "hubspot_deals",
                                    },
                                })
                            except Exception as e:
                                logger.warning("Failed to save cancellation checkpoint",
                                               extra={"job_id": job_id, "error": str(e)})
                        break

                # ---- Pause check ----
                if page_count % pause_check_interval == 0:
                    if check_pause_callback and check_pause_callback(job_id):
                        logger.info(
                            "Extraction paused by user",
                            extra={"operation": "data_extraction", "job_id": job_id,
                                   "page_number": page_count + 1,
                                   "total_processed": total_records},
                        )
                        if checkpoint_callback:
                            try:
                                checkpoint_callback(job_id, {
                                    "phase": "main_data_paused",
                                    "records_processed": total_records,
                                    "cursor": after,
                                    "page_number": page_count,
                                    "batch_size": 100,
                                    "checkpoint_data": {
                                        "pause_reason": "user_requested",
                                        "paused_at_page": page_count,
                                        "paused_at": datetime.now(timezone.utc).isoformat(),
                                        "service": "hubspot_deals",
                                    },
                                })
                            except Exception as e:
                                logger.warning("Failed to save pause checkpoint",
                                               extra={"job_id": job_id, "error": str(e)})
                        break

                logger.debug(
                    "Fetching deals page",
                    extra={"operation": "data_extraction", "job_id": job_id,
                           "page_number": page_count + 1, "cursor": after},
                )

                # ---- Fetch one page from HubSpot ----
                data = api_service.get_deals(
                    access_token=access_token,
                    limit=100,
                    after=after,
                    properties=requested_properties,
                    archived=include_archived,
                )

                page_records = 0
                results = data.get("results", []) if isinstance(data, dict) else []

                for record in results:
                    # Allow a fast pause response mid-page
                    if check_pause_callback and check_pause_callback(job_id):
                        logger.info(
                            "Extraction paused mid-page",
                            extra={"operation": "data_extraction", "job_id": job_id,
                                   "page_number": page_count + 1,
                                   "records_in_page": page_records,
                                   "total_processed": total_records + page_records},
                        )
                        if checkpoint_callback:
                            try:
                                checkpoint_callback(job_id, {
                                    "phase": "main_data_paused_mid_page",
                                    "records_processed": total_records + page_records,
                                    "cursor": after,
                                    "page_number": page_count,
                                    "batch_size": 100,
                                    "checkpoint_data": {
                                        "pause_reason": "user_requested_mid_page",
                                        "paused_at_page": page_count,
                                        "records_completed_in_page": page_records,
                                        "paused_at": datetime.now(timezone.utc).isoformat(),
                                        "service": "hubspot_deals",
                                    },
                                })
                            except Exception as e:
                                logger.warning("Failed to save mid-page pause checkpoint",
                                               extra={"job_id": job_id, "error": str(e)})
                        return  # exit the generator

                    # ---- Transform + metadata, then yield ----
                    row = transform_deal(
                        record,
                        scan_id=job_id,
                        tenant_id=organization_id,
                        page_number=page_count + 1,
                    )
                    yield row
                    page_records += 1

                total_records += page_records
                page_count += 1

                # ---- Periodic checkpoint every N pages ----
                if checkpoint_callback and page_count % checkpoint_interval == 0:
                    try:
                        next_cursor = (
                            data.get("paging", {}).get("next", {}).get("after")
                            if isinstance(data, dict) else None
                        )
                        checkpoint_callback(job_id, {
                            "phase": "main_data",
                            "records_processed": total_records,
                            "cursor": next_cursor,
                            "page_number": page_count,
                            "batch_size": 100,
                            "checkpoint_data": {
                                "pages_processed": page_count,
                                "last_page_records": page_records,
                                "service": "hubspot_deals",
                            },
                        })
                        logger.debug("Checkpoint saved",
                                     extra={"operation": "data_extraction", "job_id": job_id,
                                            "page_number": page_count,
                                            "total_records": total_records})
                    except Exception as checkpoint_error:
                        logger.warning("Failed to save checkpoint",
                                       extra={"operation": "data_extraction", "job_id": job_id,
                                              "error": str(checkpoint_error)})

                # ---- HubSpot cursor pagination: advance or finish ----
                next_after = (
                    data.get("paging", {}).get("next", {}).get("after")
                    if isinstance(data, dict) else None
                )
                if next_after:
                    after = next_after
                else:
                    # No more pages -> save final checkpoint and stop
                    if checkpoint_callback:
                        try:
                            checkpoint_callback(job_id, {
                                "phase": "main_data_completed",
                                "records_processed": total_records,
                                "cursor": None,
                                "page_number": page_count,
                                "batch_size": 100,
                                "checkpoint_data": {
                                    "completion_status": "success",
                                    "total_pages": page_count,
                                    "final_total": total_records,
                                    "service": "hubspot_deals",
                                },
                            })
                        except Exception as e:
                            logger.warning("Failed to save final checkpoint",
                                           extra={"job_id": job_id, "error": str(e)})

                    logger.info(
                        "Deals extraction completed",
                        extra={"operation": "data_extraction", "job_id": job_id,
                               "total_records": total_records, "total_pages": page_count},
                    )
                    break

            except Exception as e:
                logger.error(
                    "Error fetching deals page",
                    extra={"operation": "data_extraction", "job_id": job_id,
                           "page_number": page_count + 1, "error": str(e)},
                    exc_info=True,
                )
                if checkpoint_callback:
                    try:
                        checkpoint_callback(job_id, {
                            "phase": "main_data_error",
                            "records_processed": total_records,
                            "cursor": after,
                            "page_number": page_count,
                            "batch_size": 100,
                            "checkpoint_data": {
                                "error": str(e),
                                "error_page": page_count + 1,
                                "recovery_cursor": after,
                                "service": "hubspot_deals",
                            },
                        })
                    except Exception:
                        pass
                raise e

    return [get_main_data]
