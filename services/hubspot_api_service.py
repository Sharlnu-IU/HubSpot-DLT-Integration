"""
HubSpot Deals API Service
=========================

Service for interacting with the HubSpot CRM v3 API to extract *deals*.

Design notes
------------
* The HubSpot private-app access token is passed **per call** (it originates
  from the scan request body, ``config.auth.accessToken``), not stored on the
  instance permanently.
* ``get_deals()`` returns the **raw HubSpot response** for a single page
  (``{"results": [...], "paging": {"next": {"after": ...}}}``). The pagination
  loop and the flatten/type-conversion of ``properties`` live in
  ``data_source.py`` (Task 3.3), keeping this class a thin, well-behaved client.
* Rate limiting: HubSpot private apps allow roughly 150 requests / 10s on
  Professional/Enterprise (lower on Free/Starter). This client honors
  ``429 Too Many Requests`` using the ``Retry-After`` header with exponential
  backoff.
"""

import time
import requests
from typing import Any, Dict, List, Optional
from datetime import datetime

from loki_logger import get_logger, log_api_call


class HubSpotDealsAPIService:
    """Thin client for the HubSpot CRM v3 Deals API."""

    DEALS_PATH = "/crm/v3/objects/deals"
    PROPERTIES_PATH = "/crm/v3/properties/deals"

    # Deal properties requested by default when the caller doesn't specify any.
    DEFAULT_PROPERTIES: List[str] = [
        "dealname", "amount", "dealstage", "pipeline", "dealtype",
        "closedate", "createdate", "hs_lastmodifieddate",
        "hubspot_owner_id", "description", "hs_object_id",
    ]

    def __init__(
        self,
        base_url: str = "https://api.hubapi.com",
        timeout: int = 30,
        max_retries: int = 3,
        test_delay_seconds: float = 0,
    ):
        # Guard against an accidentally-empty/placeholder base URL from config.
        if not base_url or "example.com" in base_url:
            base_url = "https://api.hubapi.com"

        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.max_retries = max_retries
        # Optional artificial delay so cancel/pause can be exercised on tiny datasets.
        self.test_delay_seconds = test_delay_seconds

        self.logger = get_logger(__name__)
        self.session = requests.Session()
        self.session.headers.update({
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "HubSpot-Deals-Extraction-Service/1.0",
        })

        self.logger.debug(
            "HubSpot deals API service initialized",
            extra={
                "operation": "api_service_init",
                "base_url": self.base_url,
                "timeout": self.timeout,
                "max_retries": self.max_retries,
            },
        )

    # ------------------------------------------------------------------ #
    # Auth helpers
    # ------------------------------------------------------------------ #
    def set_access_token(self, token: str) -> None:
        """Attach the HubSpot private-app token as a Bearer credential."""
        self.session.headers.update({"Authorization": f"Bearer {token}"})

    @staticmethod
    def _auth_headers(access_token: str) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    # ------------------------------------------------------------------ #
    # Core: fetch one page of deals
    # ------------------------------------------------------------------ #
    def get_deals(
        self,
        access_token: str,
        limit: int = 100,
        after: Optional[str] = None,
        properties: Optional[List[str]] = None,
        archived: bool = False,
        **kwargs: Any,
    ) -> Dict[str, Any]:
        """
        Fetch a single page of deals from ``GET /crm/v3/objects/deals``.

        Parameters
        ----------
        access_token : str   HubSpot private-app token.
        limit : int          Page size (HubSpot max is 100; clamped).
        after : str | None    Paging cursor from a previous ``paging.next.after``.
        properties : list     Deal properties to return (defaults to DEFAULT_PROPERTIES).
        archived : bool       Whether to return archived deals.

        Returns
        -------
        dict  The raw HubSpot response: ``{"results": [...], "paging": {...}}``.

        Raises
        ------
        requests.exceptions.HTTPError / RequestException on non-recoverable errors,
        with the HubSpot status code and message logged for diagnosis.
        """
        start_time = datetime.utcnow()

        # Simulate a slow upstream so cancel/pause can be tested on 5 records.
        if self.test_delay_seconds > 0:
            time.sleep(self.test_delay_seconds)

        url = f"{self.base_url}{self.DEALS_PATH}"
        headers = self._auth_headers(access_token)

        params: Dict[str, Any] = {
            "limit": min(int(limit), 100),
            "archived": "true" if archived else "false",
            "properties": ",".join(properties or self.DEFAULT_PROPERTIES),
        }
        if after:
            params["after"] = after
        # Pass through any extra HubSpot params the caller supplies (excluding internals).
        for key, value in kwargs.items():
            if not key.startswith("_") and key not in ("scan_id", "organization_id"):
                params[key] = value

        attempt = 0
        while True:
            attempt += 1
            try:
                response = self.session.get(
                    url, params=params, headers=headers, timeout=self.timeout
                )

                # ---- Rate limiting (429): honor Retry-After, back off, retry ----
                if response.status_code == 429 and attempt <= self.max_retries:
                    retry_after = self._retry_after_seconds(response, attempt)
                    self.logger.warning(
                        "HubSpot rate limit hit; backing off",
                        extra={
                            "operation": "get_deals",
                            "status_code": 429,
                            "attempt": attempt,
                            "retry_after": retry_after,
                        },
                    )
                    time.sleep(retry_after)
                    continue

                # ---- Explicit handling for common auth/permission errors ----
                if response.status_code in (401, 403, 404):
                    self._log_client_error(response)

                response.raise_for_status()

                data = response.json()
                duration_ms = (datetime.utcnow() - start_time).total_seconds() * 1000

                self.logger.info(
                    "Deals page retrieved",
                    extra={
                        "operation": "get_deals",
                        "status_code": response.status_code,
                        "duration_ms": round(duration_ms, 2),
                        "result_count": len(data.get("results", [])),
                        "has_more": bool(data.get("paging", {}).get("next")),
                        "attempt": attempt,
                    },
                )
                log_api_call(
                    self.logger, "hubspot_deals_get_deals",
                    method="GET", status_code=response.status_code,
                    duration_ms=round(duration_ms, 2),
                )
                return data

            except requests.exceptions.HTTPError as e:
                # Retry transient 5xx a few times; otherwise surface the error.
                status = getattr(e.response, "status_code", None)
                if status and 500 <= status < 600 and attempt <= self.max_retries:
                    backoff = min(2 ** attempt, 30)
                    self.logger.warning(
                        "HubSpot 5xx; retrying",
                        extra={"operation": "get_deals", "status_code": status,
                               "attempt": attempt, "backoff": backoff},
                    )
                    time.sleep(backoff)
                    continue
                self._log_request_exception(e, start_time)
                raise
            except requests.exceptions.RequestException as e:
                # Network / timeout errors: retry a couple of times, then raise.
                if attempt <= self.max_retries:
                    backoff = min(2 ** attempt, 30)
                    self.logger.warning(
                        "HubSpot request error; retrying",
                        extra={"operation": "get_deals", "error": str(e),
                               "attempt": attempt, "backoff": backoff},
                    )
                    time.sleep(backoff)
                    continue
                self._log_request_exception(e, start_time)
                raise

    # ------------------------------------------------------------------ #
    # Credential validation
    # ------------------------------------------------------------------ #
    def validate_credentials(self, access_token: str) -> bool:
        """
        Cheap check that the token works and has deals read access.
        Performs a 1-record deals request and inspects the status code.
        """
        url = f"{self.base_url}{self.DEALS_PATH}"
        try:
            response = self.session.get(
                url,
                params={"limit": 1, "archived": "false"},
                headers=self._auth_headers(access_token),
                timeout=self.timeout,
            )
            if response.status_code == 200:
                self.logger.info("HubSpot credential validation OK",
                                 extra={"operation": "validate_credentials"})
                return True

            self.logger.warning(
                "HubSpot credential validation failed",
                extra={
                    "operation": "validate_credentials",
                    "status_code": response.status_code,
                    "hint": self._status_hint(response.status_code),
                },
            )
            return False
        except requests.exceptions.RequestException as e:
            self.logger.error(
                "HubSpot credential validation error",
                extra={"operation": "validate_credentials", "error": str(e)},
                exc_info=True,
            )
            return False

    # Backwards-compatible alias (the template used validate_token()).
    def validate_token(self, access_token: str) -> bool:
        return self.validate_credentials(access_token)

    # ------------------------------------------------------------------ #
    # Optional helper: discover deal properties
    # ------------------------------------------------------------------ #
    def get_deal_properties(self, access_token: str) -> Dict[str, Any]:
        """GET /crm/v3/properties/deals — list all deal property definitions."""
        url = f"{self.base_url}{self.PROPERTIES_PATH}"
        response = self.session.get(
            url, headers=self._auth_headers(access_token), timeout=self.timeout
        )
        if response.status_code == 429:
            time.sleep(self._retry_after_seconds(response, 1))
            response = self.session.get(
                url, headers=self._auth_headers(access_token), timeout=self.timeout
            )
        response.raise_for_status()
        return response.json()

    # ------------------------------------------------------------------ #
    # Internals
    # ------------------------------------------------------------------ #
    @staticmethod
    def _retry_after_seconds(response: requests.Response, attempt: int) -> float:
        """Prefer HubSpot's Retry-After header; fall back to exponential backoff."""
        header = response.headers.get("Retry-After")
        if header:
            try:
                return float(header)
            except ValueError:
                pass
        return min(2 ** attempt, 30)

    @staticmethod
    def _status_hint(status_code: Optional[int]) -> str:
        return {
            400: "Bad request — check query parameters.",
            401: "Unauthorized — token missing/expired/malformed.",
            403: "Forbidden — private app lacks 'crm.objects.deals.read' scope.",
            404: "Not found — check the endpoint/deal id.",
            429: "Rate limited — slow down; honor Retry-After.",
        }.get(status_code or 0, "Unexpected error from HubSpot.")

    def _log_client_error(self, response: requests.Response) -> None:
        self.logger.error(
            "HubSpot client error",
            extra={
                "operation": "get_deals",
                "status_code": response.status_code,
                "hint": self._status_hint(response.status_code),
                "body": response.text[:500],
            },
        )

    def _log_request_exception(self, e: Exception, start_time: datetime) -> None:
        duration_ms = (datetime.utcnow() - start_time).total_seconds() * 1000
        status = getattr(getattr(e, "response", None), "status_code", None)
        self.logger.error(
            "HubSpot request failed",
            extra={
                "operation": "get_deals",
                "error": str(e),
                "status_code": status,
                "hint": self._status_hint(status),
                "duration_ms": round(duration_ms, 2),
            },
            exc_info=True,
        )
        log_api_call(
            self.logger, "hubspot_deals_get_deals",
            method="GET", status_code=status or 500,
            duration_ms=round(duration_ms, 2),
        )
