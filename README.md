<img src="https://github.com/geertmeersman/solaredge_web/raw/main/custom_components/solaredge_web/brand/icon.png"
     alt="SolarEdge Web Logo"
     align="right"
     style="width: 200px; margin-right: 10px;" />

# SolarEdge Web for Home Assistant

A Home Assistant integration to monitor your **SolarEdge** solar installation via the SolarEdge monitoring portal.

Uses the SolarEdge monitoring website (https://monitoring.solaredge.com) — no API key required.

## Features

- ⚡ Current power production (W)
- 📊 Energy today (Wh)
- 📅 Energy this year (Wh)
- 🔋 Lifetime energy (Wh)
- 🌿 Lifetime CO2 saved (kg)
- 🌳 Lifetime trees planted equivalent
- 🔗 Connectivity status
- 🏠 Site info (address, location, installation date, peak power)
- 👤 User info (name, locale, country)
- 🔧 Optimizer count & model
- 📈 Daily energy history (365 days, stored locally)
- ☀️ PVOutput automatic daily upload (optional)

---

[![Maintainer](https://img.shields.io/badge/maintainer-Geert%20Meersman-green?style=for-the-badge&logo=github)](https://github.com/geertmeersman)
[![Buy me an Omer](https://img.shields.io/badge/Buy%20me%20an%20Omer-donate-yellow?style=for-the-badge&logo=buymeacoffee)](https://www.buymeacoffee.com/geertmeersman)

[![MIT License](https://img.shields.io/github/license/geertmeersman/solaredge_web?style=flat-square)](https://github.com/geertmeersman/solaredge_web/blob/master/LICENSE)
[![GitHub Issues](https://img.shields.io/github/issues/geertmeersman/solaredge_web)](https://github.com/geertmeersman/solaredge_web/issues)
[![PRs Welcome](https://img.shields.io/badge/PRs-Welcome-brightgreen.svg)](https://github.com/geertmeersman/solaredge_web/pulls)

[![Validation Status](https://github.com/geertmeersman/solaredge_web/actions/workflows/validate.yml/badge.svg)](https://github.com/geertmeersman/solaredge_web/actions/workflows/validate.yml)
[![Python](https://img.shields.io/badge/Python-FFD43B?logo=python)](https://github.com/geertmeersman/solaredge_web/search?l=python)
[![Latest Release](https://img.shields.io/github/v/release/geertmeersman/solaredge_web?logo=github)](https://github.com/geertmeersman/solaredge_web/releases)
[![Downloads (latest release)](https://img.shields.io/github/downloads/geertmeersman/solaredge_web/latest/total)](https://github.com/geertmeersman/solaredge_web/releases/latest)
[![Last Commit](https://img.shields.io/github/last-commit/geertmeersman/solaredge_web)](https://github.com/geertmeersman/solaredge_web/commits)

---

## Table of contents

- [SolarEdge Web for Home Assistant](#solaredge-web-for-home-assistant)
  - [Features](#features)
  - [Table of contents](#table-of-contents)
  - [Device structure](#device-structure)
  - [Sensors](#sensors)
  - [PVOutput](#pvoutput)
  - [Installation](#installation)
    - [Using the Home Assistant Marketplace (recommended)](#using-the-home-assistant-marketplace-recommended)
    - [Manual](#manual)
  - [Contributions are welcome!](#contributions-are-welcome)

## Device structure

The integration creates a hierarchy of three devices:

```
Site: <site name>
└── Inverter: <serial number> (<model>)
    └── Optimizers: <count>x <model>
```

- **Site** — service device representing the SolarEdge installation
- **Inverter** — physical inverter with serial number and model (child of site)
- **Optimizers** — optimizer group with count and model (child of inverter)

## Sensors

### Site device

| Sensor | Description |
|--------|-------------|
| `connectivity` | Site connectivity status |
| `site_info` | Site status with address, location, installation date and peak power as attributes |
| `user_info` | Account holder name with locale, country and unit preferences as attributes |
| `energy_today` | Energy produced today in Wh |
| `energy_this_year` | Energy produced this year in Wh (with per-year breakdown as attributes) |
| `lifetime_energy` | Total lifetime energy in Wh |
| `lifetime_co2_saved` | Lifetime CO2 saved in kg |
| `lifetime_trees` | Lifetime trees planted equivalent |
| `energy_history` | Daily energy history (365 days) with full history as attributes |

### Inverter device

| Sensor | Description |
|--------|-------------|
| `current_power` | Current power production in W |
| `max_ac_power` | Max AC power in W |

### Optimizers device

| Sensor | Description |
|--------|-------------|
| `optimizer_count` | Number of optimizers with model and inverter serial as attributes |

## PVOutput

This integration can automatically upload your daily energy production to [PVOutput](https://pvoutput.org).

### Setup

1. Create a free account at https://pvoutput.org
2. Go to **Settings** and note your **API Key** and **System ID**
3. During the integration setup, enter these in the optional **PVOutput** step
4. Or configure them later via **Settings > Devices & Services > SolarEdge Web > Configure**

### Behaviour

- **Automatic daily upload** — today's energy is uploaded automatically once per day
- **Backfill on startup** — all missing days from the last 60 days are uploaded on startup (free account limit)
- **Force upload button** — the `Upload to PVOutput` button triggers an immediate upload of all missing days
- Uploads respect the PVOutput rate limit of **60 requests/hour** (62s delay between requests)

> **Note:** Bulk upload requires a PVOutput donation account. This integration uses single-day uploads, compatible with free accounts.

## Installation

### Using the [Home Assistant Marketplace](https://www.home-assistant.io/integrations/marketplace/) (recommended)

**Click on this button:**

[![Open your Home Assistant instance and open the repository inside the Home Assistant Marketplace.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=geertmeersman&repository=solaredge_web&category=integration)

**or follow these steps:**

1. Simply search for `SolarEdge Web` in the Home Assistant Marketplace and install it easily.
2. Restart Home Assistant
3. Go to **Settings > Devices & Services > Integrations** and add `SolarEdge Web`.
4. Enter your SolarEdge monitoring portal email, password and site ID.

### Manual Installation

1. Copy the `custom_components/solaredge_web` directory to `config/custom_components/solaredge_web` in your Home Assistant setup.
2. Restart Home Assistant.
3. Follow steps 3 and 4 from the Marketplace installation.

---

## Contributions

Contributions are welcome! Please read the [Contribution Guidelines](CONTRIBUTING.md) before submitting a PR.

---

## Debugging

If you encounter issues, enable debug logging to see exactly what the integration is doing:

1. Go to **Settings → Devices & Services** and select the **SolarEdge Web** integration
2. Select **Menu (⋮) → Enable debug logging**
3. Reproduce the problem
4. Select **Menu (⋮) → Disable debug logging** — the log file will be downloaded automatically

If the problem occurs during setup (before the integration is listed), open it directly:
`/config/integrations/integration/solaredge_web`

See the [HA troubleshooting docs](https://www.home-assistant.io/docs/configuration/troubleshooting/#debug-logs-and-diagnostics) for more info.

> PII fields (name, email, address, coordinates) are automatically masked in the debug output.

---

## Code Origin

This integration was developed by analyzing network requests made by the SolarEdge monitoring website. The goal is to monitor your solar installation directly in Home Assistant without needing an API key.

🚨 **Disclaimer:** This project is not affiliated with SolarEdge.
