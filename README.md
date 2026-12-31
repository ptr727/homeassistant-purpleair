# homeassistant-purpleair <!-- omit from toc -->

A Home Assistant custom integration for PurpleAir air-quality sensors.

It reads [PurpleAir][purpleair-link] sensors through the PurpleAir API and needs a PurpleAir API key.
It installs through the Home Assistant Marketplace.

<!-- ha-marketplace:exclude-start -->

[![Open this integration in the Marketplace][marketplace-shield]][marketplace-link]

<!-- ha-marketplace:exclude-end -->

## Differences From the Built-in Integration <!-- omit from toc -->

Home Assistant includes its own [PurpleAir integration][ha-purpleair-link]. This one is separate, and the two can run side by side. Both give the same basic readings at the same refresh interval. This one never reads the other's settings, so it needs its own API key and sensors. This table compares it with the one in Home Assistant 2026.12:

| | This integration | Built-in integration |
| --- | --- | --- |
| **Private sensors** | Supported, with a Read Key for each sensor | Not supported |
| **Your own sensors** | Free to query with their Read Key | Use API points |
| **Adding a sensor** | Map search, or sensor index | Map search |
| **Data requested** | Only what enabled entities need, with device details once a day | Every field on every refresh |
| **Unavailable when** | The request fails or leaves the sensor out, the sensor stops reporting or has no PM data, or its two channels disagree. The sensor health entities need only a successful request that returns the sensor | The request fails |
| **API points** | Balance and usage sensors, with a repair issue when points run low or out | Not shown |
| **Extra PM2.5 sensors** | EPA-corrected, US AQI, ALT, and averages from 10 minutes to 1 week | None |
| **Sensor health** | Confidence, channel state, channel flags, and last seen | None |
| **VOC** | Off by default, and only on sensors with the gas-sensing hardware | On by default for every sensor |
| **Changing the API key** | At any time | Only after PurpleAir rejects the key |
| **Installation** | From the Marketplace | Part of Home Assistant |

<!-- ha-marketplace:exclude-start -->

## Build and Distribution <!-- omit from toc -->

- **Source Code**: [GitHub][github-link] for source, issues, and CI/CD pipelines.
- **Versioned Releases**: [GitHub Releases][releases-link] for version-tagged source archives and the `ptr727_purpleair.zip` integration archive that the Marketplace installs.

### Build Status <!-- omit from toc -->

[![Build Status][buildstatus-shield]][actions-link]\
[![Last Commit][lastcommit-shield]][commits-link]\
[![Coverage][coverage-shield]][coverage-link]\
[![Quality Scale][qualityscale-shield]][qualityscale]\
[![Home Assistant][haversion-shield]][haversion-link]

### Releases <!-- omit from toc -->

Releases ship on demand.

[![GitHub Release][releaseversion-shield]][releases-link]\
[![GitHub Pre-Release][prereleaseversion-shield]][releases-link]

### Release Notes <!-- omit from toc -->

**Version 2.0**:

- **Breaking**: the integration has a new domain, so an existing install has to be removed and added again. See [Move From Version 1.0](#move-from-version-10).
- **Breaking**: settings are not imported from the built-in integration.
- **Breaking**: Home Assistant 2026.11 is the minimum version.
- Runs beside the built-in PurpleAir integration.

See [Release History][history] for complete release notes and older versions.

## Table of Contents <!-- omit from toc -->

- [Overview](#overview)
- [Requirements](#requirements)
- [Installation](#installation)
  - [Install From the Marketplace](#install-from-the-marketplace)
  - [Install Manually](#install-manually)
  - [Move From Version 1.0](#move-from-version-10)
- [Configuration](#configuration)
  - [1. Get a PurpleAir API Key](#1-get-a-purpleair-api-key)
  - [2. Add the Integration in Home Assistant](#2-add-the-integration-in-home-assistant)
  - [3. Add Sensors](#3-add-sensors)
  - [Account-Level Diagnostics](#account-level-diagnostics)
- [Entities](#entities)
- [Sensor Behavior and Calibration](#sensor-behavior-and-calibration)
  - [PM2.5 Mass Concentration](#pm25-mass-concentration)
  - [Rolling Averages](#rolling-averages)
  - [Internal Temperature and Humidity](#internal-temperature-and-humidity)
  - [Volatile Organic Compounds](#volatile-organic-compounds)
  - [EPA-Corrected PM2.5 (`PM2.5 EPA Mass Concentration`)](#epa-corrected-pm25-pm25-epa-mass-concentration)
  - [US AQI from 24-Hour PM2.5 (`PM2.5 Air Quality Index`)](#us-aqi-from-24-hour-pm25-pm25-air-quality-index)
  - [Availability Signals](#availability-signals)
  - [API Points and Field Selection](#api-points-and-field-selection)
- [Read Keys](#read-keys)
  - [Switch an Existing Sensor to a Read Key](#switch-an-existing-sensor-to-a-read-key)
- [Known Limitations](#known-limitations)
- [Troubleshooting](#troubleshooting)
- [Removal](#removal)
- [Questions or Issues](#questions-or-issues)
- [Contributing](#contributing)
- [3rd Party Tools](#3rd-party-tools)
- [Credits](#credits)
- [License](#license)

<!-- ha-marketplace:exclude-end -->

## Overview

The integration creates a device for each PurpleAir sensor you add, and one for your PurpleAir account. Each sensor is a config subentry with its own optional Read Key.

It follows the platinum tier of the [Home Assistant quality scale][qualityscale-rules-link]. Home Assistant rates only its built-in integrations, so this rating is our own. See [`quality_scale.yaml`][qualityscale].

**Why private sensor support matters**:

**PurpleAir uses a points for data access model**, see [PurpleAir Community: API Pricing][purpleair-api-pricing-link] for details. New accounts start with enough points to run for about a month using this integration, before more points may need to be purchased.

**Sensor owners can access data for their own sensors free of charge**, see [PurpleAir community: API points for sensor owners][free-points-link]. To run this integration long-term at no cost for your own sensors, use the **Read Key** that was provided via email during sensor registration.

## Requirements

- Home Assistant 2026.11 or later.
- A PurpleAir account with an API key. See [1. Get a PurpleAir API Key][get-api-key].
- API points, or the Read Key of each sensor you own. A sensor queried with its own Read Key costs no points.
- An internet connection, since the readings come from the PurpleAir cloud.

<!-- ha-marketplace:exclude-start -->

## Installation

### Install From the Marketplace

The Marketplace is built into Home Assistant 2026.11 and later, where it replaced HACS.

1. Open **Settings -> Marketplace** and search for **PurpleAir (custom)**. Or open it with the button below.
1. Install it. Restart Home Assistant if **Settings -> System -> Repairs** asks for it.
1. Add your API key and sensors as [Configuration][configuration] describes.

[![Open this integration in the Marketplace][marketplace-shield]][marketplace-link]

### Install Manually

Copy `custom_components/ptr727_purpleair/` into your Home Assistant `<config>/custom_components/` directory and restart Home Assistant.

### Move From Version 1.0

Version 2.0 has a new integration domain, so it does not take over a version 1.0 install. The Marketplace refuses to update version 1.0 to it, so follow these steps instead.

Version 1.0 stops loading once Home Assistant installs version 2.0 of the PurpleAir library. That happens when you update Home Assistant on Home Assistant OS or in a container. Every entity of version 1.0 is then unavailable until you move.

1. Save your PurpleAir API key and the Read Key of each sensor.
1. Write down what you changed on the PurpleAir devices and entities: names, areas, entity IDs, and which entities you enabled or disabled. Deleting the entry removes these changes.
1. If version 1.0 does not load, delete `<config>/custom_components/purpleair/` and restart Home Assistant before you delete the entry. Otherwise its devices and entities stay behind.
1. Delete each PurpleAir entry in **Settings -> Devices & services**. If the log has an import error for `purpleair`, first repair the built-in integration as described below.
1. If the Marketplace still lists version 1.0 as installed, uninstall it. Delete `<config>/custom_components/purpleair/` if it is still there. If you removed anything in this step, restart Home Assistant.
1. Install version 2.0, then add your API key and sensors.
1. Set your names, areas, entity IDs, and enabled entities again. An entity with the same entity ID as before continues its history.
1. Check that your automations and dashboards still find their entities. Most default entity IDs stay the same. Those of the organization and VOC sensors can change if version 1.0 took over your settings from the built-in integration. Those of the organization sensors also change if the title of your version 1.0 entry was an email address.

The built-in integration can fail to load after the move, because replacing the library of version 1.0 removes files it needs. On Home Assistant OS or a container, update Home Assistant or recreate its container to restore them. In a Python virtual environment, run `pip install --force-reinstall --no-deps aiopurpleair==2025.8.1` in it, then restart Home Assistant.

<!-- ha-marketplace:exclude-end -->

## Configuration

### 1. Get a PurpleAir API Key

- Create a free account at the [PurpleAir Developer Portal][purpleair-developer-link].
- On the [API Keys page][purpleair-keys-link] create an API key.
- On the [Projects page][purpleair-projects-link] buy points as required (not required for using your own sensors).
- Return to the keys page and copy the API key (it looks like a GUID).

### 2. Add the Integration in Home Assistant

Open **Settings -> Devices & services -> Add Integration** and select **PurpleAir (custom)**, or use the button below. Then paste your API key.

[![Add the integration to Home Assistant][configflow-shield]][configflow-link]

The entry has one option, **Show sensor location on map**, which is off by default. It adds each sensor's latitude and longitude to its entities.

### 3. Add Sensors

Each sensor is added as a **subentry** under the integration. Two methods:

- **Map search.** Pick from public sensors near a latitude/longitude/radius.
- **Manual entry.** Enter the sensor **Index** plus optional **Read Key**.
  - The Read Key is **required for private sensors** that are not shown on the public sensor map.
  - The Read Key is **required for no cost API usage** of your own sensors (the Read Key is sent via email during sensor registration). Refer to [PurpleAir community: API points for sensor owners][free-points-link].

### Account-Level Diagnostics

In addition to the per-sensor subentries, the integration registers one **organization** device per config entry. It is named `<entry-title> organization`. The entry title is the name of your PurpleAir organization, or "PurpleAir" when that name is not available or is an email address. It surfaces account-level information shared by all sensors under the same API key. It backs the **Remaining points** and **Consumption rate** diagnostic sensors (both enabled by default), plus the points-related repair issues. In **Settings -> Devices & services -> PurpleAir (custom)** this device appears under HA's "Devices that don't belong to a sub-entry" heading. That label is intentional. The organization endpoint covers an API key rather than a sensor, so the device has no subentry parent. The device also keeps entity IDs and names from colliding when you configure more than one API key.

## Entities

Every enabled entity updates every 5 minutes, except the two on the organization device, which update once a day.
To turn on an entity that is off by default, open its device page and enable it there.

| Entity | On | What it reports | Default |
| --- | --- | --- | --- |
| **PM1**, **PM2.5**, **PM10** | Each sensor | Mass concentration of particles up to that size, in µg/m³ | On |
| **Temperature**, **Humidity** | Each sensor | Readings from inside the sensor housing. See [Internal Temperature and Humidity][internal-temperature] | On |
| **Pressure** | Each sensor | Air pressure at the sensor | On |
| **Confidence** | Each sensor | How well the two particle channels agree, from 0 to 100 % | On |
| **Channel state** | Each sensor | Which particle channels the sensor has | On |
| **Last seen** | Each sensor | When the sensor last reported to PurpleAir | On |
| **Channel flags** | Each sensor | Which particle channels PurpleAir has marked as downgraded | Off |
| **PM2.5 EPA mass concentration** | Each sensor | PM2.5 with the US EPA correction. See [EPA-Corrected PM2.5][epa-corrected-pm25] | Off |
| **PM2.5 air quality index** | Each sensor | US AQI from the 24-hour average. See [US AQI from 24-Hour PM2.5][us-aqi] | Off |
| **PM2.5 ALT mass concentration** | Each sensor | PM2.5 by the ALT-CF3 formula | Off |
| **PM2.5 averages** | Each sensor | Averages over 10, 30, and 60 minutes, 6 and 24 hours, and 1 week, each its own entity | Off |
| **Count concentrations** | Each sensor | Particle counts from 0.3 to 10 µm, one entity for each of six sizes | Off |
| **Volatile organic compounds (IAQ)** | Sensors with a gas sensor | Air quality reading of the gas sensor. See [Volatile Organic Compounds][voc] | Off |
| **RSSI**, **Uptime** | Each sensor | Wi-Fi signal strength, and time since the sensor last restarted | Off |
| **Remaining points** | The organization | API points left on your PurpleAir account | On |
| **Consumption rate** | The organization | API points used per day | On |

## Sensor Behavior and Calibration

These notes explain why entities report the values they do. The integration takes two different approaches depending on how settled the underlying math is:

- **Widely-adopted, well-specified corrections are implemented in code** as disabled-by-default opt-in entities - specifically the US EPA PM2.5 humidity correction and the US EPA PM2.5 AQI. The formulas are cited below with their source documents.
- **Local, deployment-specific calibrations** (ambient temperature/humidity offsets, per-channel corrections, alternative AQI schemas) remain user-territory - the integration exposes the raw fields and the README shows template-sensor examples for the common cases.

All field semantics below are verified against the [official API documentation][purpleair-api-link].

### PM2.5 Mass Concentration

The **PM2.5** sensor returns the API's `pm2.5` field. On the real-time endpoint this field is **already**:

- indoor-vs-outdoor aware - it uses the CF=1 variant on sensors registered as indoor and the ATM variant on outdoor sensors;
- downgrade-aware - if one of the two Plantower channels is flagged as degraded, its reading is excluded from the average automatically.

See the [API docs § `pm2.5`][purpleair-api-pm25-link] for the full spec. You do not need to pick between ATM and CF=1 manually.

For the Wallace **ALT-CF3** variant (often preferred for wildfire smoke and low-concentration outdoor monitoring) enable the disabled-by-default **PM2.5 ALT mass concentration** sensor. See [the API docs § `pm2.5_alt`][purpleair-api-pm25-link] for the formula.

For US EPA-corrected PM2.5, enable the opt-in **PM2.5 EPA mass concentration** entity. See [EPA-corrected PM2.5][epa-corrected-pm25] below for the formula and source.

### Rolling Averages

The disabled-by-default **PM2.5 10/30/60-minute**, **6/24-hour**, and **1-week average** sensors expose the API's running-average fields. These are the preferred input for AQI-style reporting (e.g. the US EPA AQI is defined against a 24-hour average). Same indoor/outdoor auto-selection applies.

### Internal Temperature and Humidity

The `temperature` and `humidity` entities expose readings from **inside the sensor housing**, not ambient conditions. Per the API docs:

> *This matches the "Operating Temperature" map layer and is not representative of ambient conditions. Formulas can be applied to estimate ambient temperature.*

In practice, a PA-II reads roughly **8 °F hotter** and **4 %RH drier** than the ambient air around it. No correction is applied to the entity values - they are the raw sensor readings.

If you need an ambient estimate, use a template sensor. Example:

```yaml
template:
  - sensor:
      - name: "Backyard ambient temperature"
        device_class: temperature
        unit_of_measurement: "°F"
        # Rule of thumb: PA-II reads ~8 °F hotter than ambient.
        # See the PurpleAir community for more precise formulas.
        state: >-
          {% set t = states('sensor.backyard_temperature') | float(none) %}
          {{ (t - 8) if t is number else none }}
      - name: "Backyard ambient humidity"
        device_class: humidity
        unit_of_measurement: "%"
        # Rule of thumb: PA-II reads ~4 %RH below ambient; cap at 100.
        state: >-
          {% set h = states('sensor.backyard_humidity') | float(none) %}
          {{ [h + 4, 100] | min if h is number else none }}
```

### Volatile Organic Compounds

The disabled-by-default **Volatile organic compounds (IAQ)** entity exists only for sensors whose hardware includes a BME680 or BME688 gas sensor, such as the PA-II-ZEN. The PA-I and the original PA-II have no gas sensor.

### EPA-Corrected PM2.5 (`PM2.5 EPA Mass Concentration`)

A disabled-by-default sensor that applies the US EPA's published correction to the raw PurpleAir PM2.5 output. Reference: **"Fire and Smoke Map Sensor Data Processing"**, EPA Office of Research and Development, revised 2021, page 26 of [`dirEntryId=353088`][epa-pm25-link].

Implementation details:

- Inputs: the PurpleAir `pm2.5` field (ATM variant auto-selected for outdoor sensors) and raw `humidity`. Both are requested automatically when this sensor is enabled - you do not need to also enable the baseline PM2.5 and humidity entities.
- Uses a piecewise formula with five regions (PM < 30, 30 <= PM < 50, 50 <= PM \< 210, 210 <= PM < 260, PM >= 260) with linear blending across the two transition regions so the output is continuous at every breakpoint.
- Uses the sensor's **internal** housing humidity as input, matching how the EPA regression was fit - no ambient correction is applied to humidity here.
- Calibrated for outdoor sensors; enabling it on an indoor sensor is not meaningful.

The code lives in `pm25_epa_correction` in [`sensor.py`][sensor]. The implementation has unit tests that verify each region's formula and the continuity of every boundary.

### US AQI from 24-Hour PM2.5 (`PM2.5 Air Quality Index`)

A disabled-by-default sensor that reports the US EPA Air Quality Index for PM2.5 based on the sensor's 24-hour rolling average.

- Input: the PurpleAir `pm2.5_24hour` field (auto-selected for indoor/outdoor and excluding downgraded channels).
- Uses the breakpoint table from [AirNow - Air Quality Index (AQI) Basics][airnow-aqi-link], updated to the **2024 NAAQS revision** (Good/Moderate threshold lowered from 12.0 -> 9.0 µg/m³, higher bands tightened).
- Concentrations are truncated to 0.1 µg/m³ before lookup (40 CFR § 58 App. G), AQI within each band is linearly interpolated, and values above 500.4 µg/m³ cap at AQI 500.

The breakpoint table and lookup live in `pm25_aqi` in [`sensor.py`][sensor], and unit tests cover every band edge.

### Availability Signals

Every entity of a sensor becomes **unavailable** when either of:

- the request to PurpleAir fails, which the Home Assistant log reports with the error
- PurpleAir's response leaves the sensor out, such as a private sensor with no Read Key

Every entity except **Confidence**, **Channel state**, **Channel flags**, and **Last seen** also becomes unavailable when any of:

- both PM channels report and the sensor's `confidence` score is below 50 % (the channels disagree too much to trust the average)
- `channel_state` reports **No PM** (no PM sensor detected at all)
- `last_seen` is more than 10 minutes behind the coordinator's `data_timestamp_utc` (the sensor has stopped reporting)

A sensor with one working channel has no second channel to compare, so its `confidence` score is not checked. Such a sensor usually scores between 20 and 40, which is normal.

While PurpleAir still returns the sensor, those four entities keep their values in these three cases. They show which one applies. PurpleAir keeps returning an added sensor however long it has been silent, so **Last seen** still shows when it last reported. Only the map search leaves out a sensor that has been silent for 7 days.

Each entity logs its own availability at `INFO` under the `custom_components.ptr727_purpleair` logger. It logs the reason once when it becomes unavailable, again if the sensor gives a new reason, and once when it returns. Home Assistant does not show `INFO` messages by default. A sensor can already be unavailable when you look. Then select **Enable debug logging** in the integration's three-dot menu, reload the entry, and wait for the next refresh.

### API Points and Field Selection

PurpleAir charges API points per **field** per sensor per call. The integration takes two steps to minimize that cost:

**1. Only fetch fields for enabled entities.** Each [`PurpleAirSensorEntityDescription`][sensor] declares its required API fields. At refresh time the coordinator walks the entity registry for the config entry. It unions the `api_fields` of every enabled description. Disabled entities contribute zero API fields to the outgoing request. Enabling or disabling an entity in the UI triggers an immediate refresh so the field set reflects reality on the next cycle.

**2. Static fields are cached for 24 hours.** The API's field catalog mixes values that change every reading (PM2.5, humidity, `confidence`, `last_seen`) with values that only change on firmware updates or user actions (`name`, `hardware`, `model`, `firmware_version`, `latitude`, `longitude`). The coordinator splits them into two sets:

| Set | Fields | Fetch cadence |
| --- | --- | --- |
| `STATIC_DEVICE_FIELDS` | `name`, `hardware`, `model`, `firmware_version`, `latitude`, `longitude` | Once at setup, then every 24 h |
| `AVAILABILITY_FIELDS` | `last_seen`, `confidence`, `channel_state`, `channel_flags` | Every refresh (5 min) |
| Per-entity fields | e.g. `temperature`, `humidity`, `pm2.5`, `pm2.5_24hour` | Every refresh, only for enabled entities |

Reloading the config entry (**Settings -> Devices & services -> PurpleAir (custom)**, then **Reload** in the three-dot menu) forces an immediate static re-fetch. That is useful after a firmware update or sensor relocation.

**Measured cost** for a default install of **one sensor with its default entities**. Both rows query the same 16 fields: 4 availability, 6 default-enabled entity, and 6 static device fields. The difference is whether the static fields ride along on every refresh or only once per day:

| Scenario | Fields per refresh | Refreshes per day | Field-fetches per day |
| --- | --- | --- | --- |
| Same fields, refetched every cycle (naive) | 16 | 288 | **4,608** |
| This integration (static fields cached 24 h) | 10 + 6 once daily | 288 + 1 | **2,886** (≈ 37 % less) |

The savings here come from the static-cache split alone. A second saving comes from **not** fetching fields for disabled entities: the integration declares 32 unique fields across all entities, but a default install only fetches 16 of them. Enabling every optional entity (PM particle counts, RSSI, uptime, ALT, six rolling averages, diagnostics) raises the per-refresh set to 26 fields; disabling a sensor you aren't using immediately drops its fields out of the next refresh.

A sensor that stops reporting still uses points, unless it is queried with its own Read Key. Remove the sensor to stop that.

Free points are available for sensor owners who use their own sensor's Read Key; see [API points for sensor owners][free-points-link].

The integration tracks remaining points and consumption rate via the [Account-Level Diagnostics][account-level-diagnostics]. It raises a **PurpleAir API points are running low** repair issue when fewer than seven days of points remain at the current consumption rate. New small accounts can hit the threshold soon after install while the consumption rate stabilizes, which is expected. Two ways to clear the warning:

- **Buy more points** at the [PurpleAir Developer dashboard][purpleair-projects-link].
- **Use a per-sensor Read Key** for sensors you own. Queries to your own sensors with their Read Key cost zero points. For new sensors, enter the Read Key when adding (see [3. Add Sensors][add-sensors]). For a sensor that doesn't have a Read Key yet, see [Switch an Existing Sensor to a Read Key][switch-sensor-to-read-key].

PurpleAir reports a balance below zero for some older accounts that it does not bill, see [PurpleAir community: negative remaining points][negative-points-link]. The balance then keeps falling and the warning stays, even when you use Read Keys. Open the repair issue and select **Ignore** as long as your sensors keep updating.

A separate **PurpleAir API points are exhausted** repair issue fires (severity error) if the account runs out of points entirely; it clears automatically on the next successful refresh after points are restored.

## Read Keys

### Switch an Existing Sensor to a Read Key

If you own a sensor, switching it to use a per-sensor Read Key makes its API queries free. See [PurpleAir community: API points for sensor owners][free-points-link]. This is the recommended remediation when the [low-points repair issue][api-points-and-field-selection] fires on a small account.

In **Settings -> Devices & services -> PurpleAir (custom)**, open the three-dot menu next to the sensor and select **Configure**. Then enter the sensor's Read Key. The integration validates the key against PurpleAir before saving and reloads on success. Only the sensor's API authentication changes, so history, entity IDs, and devices are preserved. The same flow can clear an existing Read Key by leaving the field blank, or replace one that's been rotated.

The Read Key can also be added at sensor-add time for new sensors. See [3. Add Sensors][add-sensors].

## Known Limitations

- The readings come from the PurpleAir cloud. The integration does not talk to a sensor on your own network.
- The refresh interval is fixed at 5 minutes.
- Map search finds public sensors only. Add a private sensor by its index and Read Key.
- Temperature and humidity are measured inside the sensor housing, so they are not the ambient values.
- The EPA correction is meant for outdoor sensors.

## Troubleshooting

| What you see | What to do |
| --- | --- |
| Adding the integration says to use the READ key | Copy the key of type READ from the [API Keys page][purpleair-keys-link] |
| Adding a sensor says the read key does not match | Check the Read Key in the registration email for that sensor |
| Adding a sensor says it was not found, or shows an unexpected error | Check the sensor index, and the Read Key of a private sensor. The Home Assistant log may name the error |
| Home Assistant asks you to re-authenticate | PurpleAir rejected the API key. Enter a valid one |
| A repair issue says points are running low or are exhausted | Buy points, or use Read Keys for your own sensors. If the balance is below zero and your sensors keep updating, ignore the issue. See [API Points and Field Selection][api-points-and-field-selection] |
| All entities of one sensor are unavailable | PurpleAir's response leaves the sensor out, such as a private sensor with no Read Key. See [Availability Signals][availability-signals] |
| Most entities of one sensor are unavailable | Check **Confidence**, **Channel state**, and **Last seen**. See [Availability Signals][availability-signals] |
| All sensors are unavailable | PurpleAir could not be reached, or it rejected the request. The Home Assistant log names the error |
| There is no VOC entity | The sensor has no gas sensor. See [Volatile Organic Compounds][voc] |

## Removal

1. Open **Settings -> Devices & services**, select **PurpleAir (custom)**, and delete each of its entries.
1. Open **PurpleAir (custom)** in **Settings -> Marketplace** and uninstall it. After a manual install, delete `<config>/custom_components/ptr727_purpleair/` instead.
1. Restart Home Assistant.
1. Change each automation, script, and dashboard that uses its entities.

The built-in PurpleAir integration, its devices, and its entities stay as they are.

## Questions or Issues

- **Bug reports**:
  - This repository takes bug reports only. See [`CONTRIBUTING.md`][contributing] for what a report needs.
  - Check the existing [Issues][issues-link] tracker for known problems.
  - If the issue is unique and a bug, file it in [Issues][issues-link], and include all pertinent steps to reproduce the issue.
  - Attach a debug log to the report. Open **Settings -> Devices & services**, select this integration, and select **Enable debug logging** in its three-dot menu. Reproduce the issue, select **Disable debug logging** in the same menu, and download the log. The log can hold sensor names, locations, and Read Keys, and your PurpleAir organization name. Remove private details before you post it.
  - Attach the diagnostics file too, from **Download diagnostics** in the menu of the PurpleAir entry on the same page. Your API key is redacted in it, and sensor names are not. Version 1.0.213 and earlier also leave every `sensor_read_key` you entered in it, so remove those values before you post it.

<!-- ha-marketplace:exclude-start -->

## Contributing

- **Branching workflow**:
  - Feature branch -> `develop` via **squash merge**; `develop` -> `main` via **merge commit**. Both methods are pinned in the branch rulesets.
  - Only a collaborator, or one of the repository's own bots, opens a pull request, per [`CONTRIBUTING.md`][contributing].
  - CI runs on every pull request. The release zip is smoke-built only when the integration or its build inputs change.
  - Dependabot targets `main` and `develop`, and the HA-version-bump bot targets `develop`. Their pull requests auto-merge once the required check passes.
  - See [`WORKFLOW.md`][workflow] and [`OPERATIONS.md`][operations] for the full release flow and HA-version-bump process.
- **Code style**:
  - [ruff][ruff-link] (config in [`.ruff.toml`][ruff-config]), `mypy --strict`, and `pyright`. See [`CODESTYLE.md`][codestyle] and [`.editorconfig`][editorconfig]. Apply auto-fixes with `scripts/fix`, verify with `scripts/lint` (CI runs the same checks).
- **Development**:
  - See [`DEVCONTAINER.md`][devcontainer] for devcontainer development setup.
- **Repository setup**:
  - See [`AUDIT.md`][audit] "General Settings and Rulesets" and "Secrets" for repository configuration.

## 3rd Party Tools

The third-party tools, libraries, and actions this project depends on.

- [actionlint][actionlint-link]: GitHub Actions workflow linter.
- [Codecov][codecov-link]: Coverage reporting service.
- [CodeRabbit][coderabbit-link]: AI code review service.
- [Create Pull Request][create-pull-request-link]: GitHub action that opens a pull request from workspace changes.
- [cspell][cspell-link]: Spell checker.
- [Docker][docker-link]: Container build and runtime platform.
- [editorconfig-checker][editorconfig-checker-link]: Line-ending and whitespace linter.
- [GitHub Actions][github-actions-link]: CI and automation runner.
- [GitHub Copilot][github-copilot-link]: AI coding assistant and code reviewer.
- [GitHub Dependabot][github-dependabot-link]: Dependency update bot.
- [HACS][hacs-xyz-link]: Community store for Home Assistant custom integrations.
- [hassfest][hassfest-link]: Home Assistant integration validator.
- [Home Assistant][home-assistant-link]: Home automation platform.
- [jq][jq-link]: JSON processor.
- [markdownlint-cli2][markdownlint-cli2-link]: Markdown linter.
- [mypy][mypy-link]: Static type checker for Python.
- [Nerdbank.GitVersioning][nerdbank-gitversioning-link]: Version computation from git height.
- [Paths Filter][paths-filter-link]: GitHub action that filters jobs by changed paths.
- [pre-commit][pre-commit-link]: Git hook manager.
- [PurpleAir][purpleair-link]: Air quality sensor network and API.
- [pyright][pyright-link]: Static type checker for Python.
- [pytest][pytest-link]: Test framework for Python.
- [pytest-cov][pytest-cov-link]: Coverage plugin for pytest.
- [pytest-homeassistant][pytest-homeassistant-link]: Test harness for Home Assistant custom integrations.
- [Qodo][qodo-link]: AI code review service.
- [ruff][ruff-link]: Python linter and formatter.
- [ShellCheck][shellcheck-link]: Shell script linter.
- [shfmt][shfmt-link]: Shell script formatter.
- [uv][uv-link]: Python package and project manager.

<!-- ha-marketplace:exclude-end -->

## Credits

This integration is an independent implementation based on the [`home-assistant/core` PurpleAir component][ha-core-components-link].\
It was created to be maintained independently after the upstream PR [home-assistant/core#140901][ha-core-pr-link] - reducing API token usage and adding support for private sensors - was abandoned.

The original Apache 2.0 copyright is retained alongside that of the current maintainer in [LICENSE][license] and [NOTICE][notice].

## License

Licensed under the [Apache 2.0 License][license] and [NOTICE][notice]\
[![License][license-shield]][license]

<!-- Sections -->

[account-level-diagnostics]: #account-level-diagnostics
[add-sensors]: #3-add-sensors
[api-points-and-field-selection]: #api-points-and-field-selection
[availability-signals]: #availability-signals
[configuration]: #configuration
[epa-corrected-pm25]: #epa-corrected-pm25-pm25-epa-mass-concentration
[get-api-key]: #1-get-a-purpleair-api-key
[internal-temperature]: #internal-temperature-and-humidity
[switch-sensor-to-read-key]: #switch-an-existing-sensor-to-a-read-key
[us-aqi]: #us-aqi-from-24-hour-pm25-pm25-air-quality-index
[voc]: #volatile-organic-compounds

<!-- Shields -->

[buildstatus-shield]: https://img.shields.io/github/actions/workflow/status/ptr727/homeassistant-purpleair/publish-release.yml?event=schedule&logo=github&label=Build%20Status
[configflow-shield]: https://my.home-assistant.io/badges/config_flow_start.svg
[coverage-shield]: https://img.shields.io/codecov/c/github/ptr727/homeassistant-purpleair?logo=codecov&label=Coverage
[haversion-shield]: https://img.shields.io/badge/Home_Assistant-2026.11.0%2B-41BDF5?logo=homeassistant
[lastcommit-shield]: https://img.shields.io/github/last-commit/ptr727/homeassistant-purpleair?logo=github&label=Last%20Commit
[license-shield]: https://img.shields.io/github/license/ptr727/homeassistant-purpleair?label=License
[marketplace-shield]: https://my.home-assistant.io/badges/marketplace_repository.svg
[prereleaseversion-shield]: https://img.shields.io/github/v/release/ptr727/homeassistant-purpleair?include_prereleases&filter=*-g*&label=GitHub%20Pre-Release&logo=github&color=orange
[qualityscale-shield]: https://img.shields.io/badge/Quality_Scale-Platinum-9C27B0?logo=homeassistant
[releaseversion-shield]: https://img.shields.io/github/v/release/ptr727/homeassistant-purpleair?logo=github&label=GitHub%20Release

<!-- Distribution -->

[actions-link]: https://github.com/ptr727/homeassistant-purpleair/actions
[commits-link]: https://github.com/ptr727/homeassistant-purpleair/commits/main
[github-link]: https://github.com/ptr727/homeassistant-purpleair
[issues-link]: https://github.com/ptr727/homeassistant-purpleair/issues
[releases-link]: https://github.com/ptr727/homeassistant-purpleair/releases

<!-- Repo -->

[audit]: ./AUDIT.md
[codestyle]: ./CODESTYLE.md
[contributing]: ./CONTRIBUTING.md
[devcontainer]: ./DEVCONTAINER.md
[editorconfig]: ./.editorconfig
[history]: ./HISTORY.md
[license]: ./LICENSE
[notice]: ./NOTICE
[operations]: ./OPERATIONS.md
[qualityscale]: ./custom_components/ptr727_purpleair/quality_scale.yaml
[ruff-config]: ./.ruff.toml
[sensor]: ./custom_components/ptr727_purpleair/sensor.py
[workflow]: ./WORKFLOW.md

<!-- External -->

[actionlint-link]: https://github.com/rhysd/actionlint
[airnow-aqi-link]: https://www.airnow.gov/aqi/aqi-basics/
[codecov-link]: https://about.codecov.io/
[coderabbit-link]: https://www.coderabbit.ai/
[configflow-link]: https://my.home-assistant.io/redirect/config_flow_start/?domain=ptr727_purpleair
[coverage-link]: https://app.codecov.io/gh/ptr727/homeassistant-purpleair
[create-pull-request-link]: https://github.com/marketplace/actions/create-pull-request
[cspell-link]: https://cspell.org
[docker-link]: https://www.docker.com/
[editorconfig-checker-link]: https://github.com/editorconfig-checker/editorconfig-checker
[epa-pm25-link]: https://cfpub.epa.gov/si/si_public_record_report.cfm?dirEntryId=353088&Lab=CEMM
[free-points-link]: https://community.purpleair.com/t/api-points-for-sensor-owners/7525
[github-actions-link]: https://github.com/actions
[github-copilot-link]: https://github.com/features/copilot
[github-dependabot-link]: https://github.com/dependabot
[ha-core-components-link]: https://github.com/home-assistant/core/tree/dev/homeassistant/components/purpleair
[ha-core-pr-link]: https://github.com/home-assistant/core/pull/140901
[ha-purpleair-link]: https://www.home-assistant.io/integrations/purpleair/
[hacs-xyz-link]: https://hacs.xyz/
[hassfest-link]: https://github.com/home-assistant/actions
[haversion-link]: https://www.home-assistant.io/blog/categories/release-notes/
[home-assistant-link]: https://www.home-assistant.io/
[jq-link]: https://jqlang.org/
[markdownlint-cli2-link]: https://github.com/DavidAnson/markdownlint-cli2
[marketplace-link]: https://my.home-assistant.io/redirect/marketplace_repository/?owner=ptr727&repository=homeassistant-purpleair&category=integration
[mypy-link]: https://mypy-lang.org/
[negative-points-link]: https://community.purpleair.com/t/meaing-of-negative-remaining-points/8743
[nerdbank-gitversioning-link]: https://github.com/dotnet/Nerdbank.GitVersioning
[paths-filter-link]: https://github.com/dorny/paths-filter
[pre-commit-link]: https://pre-commit.com/
[purpleair-api-link]: https://api.purpleair.com/
[purpleair-api-pm25-link]: https://api.purpleair.com/#api-sensors-get-sensor-data
[purpleair-api-pricing-link]: https://community.purpleair.com/t/api-pricing/4523
[purpleair-developer-link]: https://develop.purpleair.com/
[purpleair-keys-link]: https://develop.purpleair.com/dashboards/keys
[purpleair-link]: https://www.purpleair.com/
[purpleair-projects-link]: https://develop.purpleair.com/dashboards/projects
[pyright-link]: https://github.com/microsoft/pyright
[pytest-cov-link]: https://github.com/pytest-dev/pytest-cov
[pytest-homeassistant-link]: https://pypi.org/project/pytest-homeassistant/
[pytest-link]: https://docs.pytest.org/
[qodo-link]: https://www.qodo.ai/
[qualityscale-rules-link]: https://developers.home-assistant.io/docs/core/integration-quality-scale/rules/
[ruff-link]: https://docs.astral.sh/ruff/
[shellcheck-link]: https://www.shellcheck.net/
[shfmt-link]: https://github.com/mvdan/sh
[uv-link]: https://docs.astral.sh/uv/
