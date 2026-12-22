"""Constants for the SolarEdge Web integration."""

import json
from pathlib import Path
from typing import Final

from homeassistant.const import Platform

PLATFORMS: Final = [Platform.SENSOR, Platform.BUTTON]

BASE_URL = "https://monitoring.solaredge.com/services"
COGNITO_URL = "https://cognito-idp.eu-central-1.amazonaws.com/"
COGNITO_CLIENT_ID = "ugfnsujd3384sshcjehaphlh3"
COGNITO_POOL_ID = "eu-central-1_fVUTz39em"

CONF_USERNAME = "username"
CONF_PASSWORD = "password"
CONF_SITE_ID = "site_id"
CONF_ACCESS_TOKEN = "access_token"
CONF_REFRESH_TOKEN = "refresh_token"
CONF_TOKEN_EXPIRES_AT = "token_expires_at"

STORAGE_VERSION = 1
STORAGE_KEY = "solaredge_web_{entry_id}"

LIVE_SCAN_INTERVAL = 1
DAILY_SCAN_INTERVAL = 15

PVOUTPUT_URL = "https://pvoutput.org/service/r2/addoutput.jsp"
PVOUTPUT_BULK_URL = "https://pvoutput.org/service/r2/addbatchoutput.jsp"
CONF_PVOUTPUT_API_KEY = "pvoutput_api_key"
CONF_PVOUTPUT_SYSTEM_ID = "pvoutput_system_id"

manifestfile = Path(__file__).parent / "manifest.json"
with open(manifestfile) as json_file:
    manifest_data = json.load(json_file)

DOMAIN = manifest_data.get("domain")
NAME = manifest_data.get("name")
VERSION = manifest_data.get("version")
