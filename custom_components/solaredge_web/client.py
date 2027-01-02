"""SolarEdge Web API client with Cognito authentication."""
from __future__ import annotations

import logging
import time
from datetime import datetime
from typing import Any

import aiohttp
from homeassistant.exceptions import ConfigEntryAuthFailed

from .const import (
    BASE_URL,
    COGNITO_CLIENT_ID,
    COGNITO_POOL_ID,
    COGNITO_URL,
    PVOUTPUT_BULK_URL,
    PVOUTPUT_URL,
)
from .exceptions import SolarEdgeWebAuthException, SolarEdgeWebException
from .srp import CognitoSRP

_LOGGER = logging.getLogger(__name__)

TOKEN_EXPIRY_MARGIN = 300

def _format_pvoutput_comment(dt: datetime | None = None) -> str:
    """Format PVOutput comment like 'Updated 16:35 UTC+1:00' (max 30 chars)."""
    local_dt = dt.astimezone() if dt is not None else datetime.now().astimezone()
    offset = local_dt.utcoffset()
    if offset is None:
        tz_label = "UTC"
    else:
        total_minutes = int(offset.total_seconds() // 60)
        sign = "+" if total_minutes >= 0 else "-"
        abs_minutes = abs(total_minutes)
        hours, minutes = divmod(abs_minutes, 60)
        tz_label = f"UTC{sign}{hours}:{minutes:02d}"
    return f"Updated {local_dt:%H:%M} {tz_label}"[:30]

def _mask_pii(path: str, data: Any) -> Any:
    """Mask PII fields in API responses before logging."""
    if not isinstance(data, dict):
        return data
    pii_fields = {
        "firstName", "lastName", "email", "phone",
        "homeAddress1", "homeAddress2", "zipCode",
        "siteName", "address", "address2", "latitude", "longitude",
        "accountGuid", "userId", "accountId",
    }
    return {
        k: "***" if k in pii_fields else v
        for k, v in data.items()
    }


class SolarEdgeWebClient:
    """SolarEdge Web API client."""

    def __init__(self, username: str, password: str, session, store=None) -> None:
        """Initialize the client."""
        self._username = username
        self._password = password
        self._session = session
        self._store = store
        self._access_token: str | None = None
        self._refresh_token: str | None = None
        self._expires_at: float = 0

    async def async_load_tokens(self) -> None:
        """Load tokens from store."""
        if self._store is None:
            return
        tokens = self._store.get_tokens()
        self._access_token = tokens.get("access_token")
        self._refresh_token = tokens.get("refresh_token")
        self._expires_at = tokens.get("expires_at", 0)

    async def _async_save_tokens(self, access_token: str, refresh_token: str, expires_in: int) -> None:
        """Save tokens to store."""
        self._access_token = access_token
        self._refresh_token = refresh_token
        self._expires_at = time.time() + expires_in
        if self._store:
            await self._store.async_update_tokens({
                "access_token": access_token,
                "refresh_token": refresh_token,
                "expires_at": self._expires_at,
            })

    async def _async_cognito(self, target: str, body: dict) -> dict:
        """Make a Cognito API call."""
        async with self._session.post(
            COGNITO_URL,
            json=body,
            headers={
                "Content-Type": "application/x-amz-json-1.1",
                "X-Amz-Target": f"AWSCognitoIdentityProviderService.{target}",
            },
        ) as resp:
            data = await resp.json(content_type=None)
            if resp.status != 200:
                error = data.get("__type", "")
                if "NotAuthorized" in error or "UserNotFound" in error:
                    raise SolarEdgeWebAuthException(data.get("message", "Auth failed"))
                raise SolarEdgeWebException(f"Cognito error {resp.status}: {data}")
            return data

    async def async_login(self) -> None:
        """Login via Cognito USER_SRP_AUTH."""
        srp = CognitoSRP(
            username=self._username,
            password=self._password,
            pool_id=COGNITO_POOL_ID,
            client_id=COGNITO_CLIENT_ID,
        )
        # Step 1: initiate SRP
        data = await self._async_cognito("InitiateAuth", {
            "AuthFlow": "USER_SRP_AUTH",
            "ClientId": COGNITO_CLIENT_ID,
            "AuthParameters": {
                "USERNAME": self._username,
                "SRP_A": srp.srp_a,
            },
        })
        # Step 2: respond to PASSWORD_VERIFIER challenge
        challenge_response = srp.process_challenge(data["ChallengeParameters"])
        data = await self._async_cognito("RespondToAuthChallenge", {
            "ChallengeName": "PASSWORD_VERIFIER",
            "ClientId": COGNITO_CLIENT_ID,
            "ChallengeResponses": challenge_response,
        })
        result = data.get("AuthenticationResult", {})
        await self._async_save_tokens(
            result["AccessToken"],
            result["RefreshToken"],
            result.get("ExpiresIn", 3600),
        )

    async def async_refresh_token(self) -> None:
        """Refresh the access token using the refresh token."""
        if not self._refresh_token:
            await self.async_login()
            return
        try:
            data = await self._async_cognito("InitiateAuth", {
                "AuthFlow": "REFRESH_TOKEN_AUTH",
                "ClientId": COGNITO_CLIENT_ID,
                "AuthParameters": {
                    "REFRESH_TOKEN": self._refresh_token,
                },
            })
            result = data.get("AuthenticationResult", {})
            await self._async_save_tokens(
                result["AccessToken"],
                self._refresh_token,
                result.get("ExpiresIn", 3600),
            )
        except SolarEdgeWebAuthException:
            _LOGGER.warning("Refresh token expired, re-logging in")
            await self.async_login()

    async def _async_ensure_token(self) -> str:
        """Return a valid access token."""
        if self._access_token and time.time() < self._expires_at - TOKEN_EXPIRY_MARGIN:
            return self._access_token
        await self.async_refresh_token()
        if not self._access_token:
            raise SolarEdgeWebAuthException("Failed to obtain SolarEdge access token")
        return self._access_token

    async def _async_get(self, path: str, params: dict | None = None) -> Any:
        """Perform an authenticated GET request."""
        token = await self._async_ensure_token()
        url = f"{BASE_URL}/{path}"
        async with self._session.get(
            url,
            params=params,
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
        ) as resp:
            if resp.status == 401:
                raise ConfigEntryAuthFailed("SolarEdge rejected the access token")
            if resp.status != 200:
                body = await resp.text()
                raise SolarEdgeWebException(f"HTTP {resp.status} for {path}: {body}")
            data = await resp.json(content_type=None)
            _LOGGER.debug("[API] GET %s params=%s -> %s", path, params, _mask_pii(path, data))
            return data

    async def async_get_live_power(self, site_id: str) -> dict:
        """Get live AC power."""
        return await self._async_get(f"dashboard/live-power/sites/{site_id}")

    async def async_get_power_flow(self, site_id: str) -> dict:
        """Get power flow data."""
        return await self._async_get(f"dashboard/power-flow/v2/sites/{site_id}")

    async def async_get_communication(self, site_id: str) -> dict:
        """Get connectivity status."""
        return await self._async_get(f"dashboard/site-details/{site_id}/communication")

    async def async_get_energy_today(self, site_id: str, today: str) -> dict:
        """Get energy production for today."""
        return await self._async_get(
            f"dashboard/energy/sites/{site_id}",
            params={
                "chart-time-unit": "days",
                "start-date": today,
                "end-date": today,
                "measurement-types": "production",
                "isCniViewer": "true",
            },
        )

    async def async_get_energy_range(self, site_id: str, start_date: str, end_date: str) -> dict:
        """Get daily energy production for a date range."""
        return await self._async_get(
            f"dashboard/energy/sites/{site_id}",
            params={
                "chart-time-unit": "days",
                "start-date": start_date,
                "end-date": end_date,
                "measurement-types": "production",
                "isCniViewer": "true",
            },
        )

    async def async_get_environmental_benefits(self, site_id: str) -> dict:
        """Get lifetime environmental benefits."""
        return await self._async_get(f"dashboard/environmental-benefits/sites/{site_id}")

    async def async_get_yearly_energy(self, site_id: str) -> dict:
        """Get energy per year."""
        return await self._async_get(f"dashboard/comparative-energy/{site_id}/yearly")

    async def async_get_lifetime_energy(self, site_id: str, end_date: str) -> dict:
        """Get lifetime energy production via summary of all years."""
        return await self._async_get(
            f"dashboard/energy/sites/{site_id}",
            params={
                "chart-time-unit": "years",
                "start-date": "2000-01-01",
                "end-date": end_date,
                "measurement-types": "production",
                "isCniViewer": "true",
            },
        )

    async def async_get_user_info(self) -> dict:
        """Get user info."""
        return await self._async_get("user-management/user")

    async def async_get_site_details(self, site_id: str) -> dict:
        """Get site details (used for validation)."""
        return await self._async_get(f"dashboard/site-details/{site_id}/details")

    async def async_get_equipment(self, site_id: str) -> dict:
        """Get equipment list (inverters, optimizers, etc.)."""
        return await self._async_get(f"dashboard/v2/site-details/{site_id}/equipment")

    async def async_post_pvoutput_bulk(
        self,
        system_id: str,
        api_key: str,
        entries: list[dict],
        comment: str | None = None,
    ) -> None:
        """Bulk upload daily outputs to PVOutput (max 30 per call)."""
        data_str = ";".join(
            f"{e['date'].replace('-', '')}:{int(e['energy_wh'])}"
            for e in entries
        )
        payload: dict[str, str] = {"data": data_str, "sid": system_id, "c": "1"}
        if comment:
            _LOGGER.debug("PVOutput bulk API does not support per-entry comments; ignoring '%s'", comment)
        try:
            async with self._session.post(
                PVOUTPUT_BULK_URL,
                data=payload,
                headers={"X-Pvoutput-Apikey": api_key, "X-Pvoutput-SystemId": system_id},
                timeout=aiohttp.ClientTimeout(total=30),
            ) as resp:
                if resp.status not in (200, 201):
                    body = await resp.text()
                    raise SolarEdgeWebException(f"PVOutput bulk upload failed {resp.status}: {body}")
        except aiohttp.ClientConnectionError as err:
            raise SolarEdgeWebException(f"PVOutput unreachable: {err}") from err
        except TimeoutError as err:
            raise SolarEdgeWebException("PVOutput connection timed out") from err

    async def async_post_pvoutput_day(
        self,
        system_id: str,
        api_key: str,
        date: str,
        energy_wh: float,
        comment: str | None = None,
        auto_comment: bool = True,
    ) -> None:
        """Upload a single day output to PVOutput."""
        resolved_comment = comment if comment is not None else (_format_pvoutput_comment() if auto_comment else None)
        payload: dict[str, str | int] = {
            "d": date.replace("-", ""),
            "g": int(energy_wh),
            "sid": system_id,
        }
        if resolved_comment:
            payload["cm"] = resolved_comment[:30]
        try:
            async with self._session.post(
                PVOUTPUT_URL,
                data=payload,
                headers={"X-Pvoutput-Apikey": api_key, "X-Pvoutput-SystemId": system_id},
                timeout=aiohttp.ClientTimeout(total=30),
            ) as resp:
                if resp.status not in (200, 201):
                    body = await resp.text()
                    raise SolarEdgeWebException(f"PVOutput upload failed {resp.status}: {body}")
        except aiohttp.ClientConnectionError as err:
            raise SolarEdgeWebException(f"PVOutput unreachable: {err}") from err
        except TimeoutError as err:
            raise SolarEdgeWebException("PVOutput connection timed out") from err
