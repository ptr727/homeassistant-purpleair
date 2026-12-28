# homeassistant-purpleair <!-- omit from toc -->

A Home Assistant custom integration for PurpleAir air-quality sensors.

It reads [PurpleAir][purpleair-link] sensors through the PurpleAir API, and it installs through HACS as a custom repository or by hand.

## Build and Distribution <!-- omit from toc -->

- **Source Code**: [GitHub][github-link] for source, issues, and CI/CD pipelines.
- **Versioned Releases**: [GitHub Releases][releases-link] for version-tagged source archives and the `purpleair.zip` integration archive that HACS installs.

### Build Status <!-- omit from toc -->

[![Build Status][buildstatus-shield]][actions-link]\
[![Last Commit][lastcommit-shield]][commits-link]\
[![Coverage][coverage-shield]][coverage-link]\
[![HACS Custom][hacs-shield]][hacs-link]\
[![Quality Scale][qualityscale-shield]][qualityscale]\
[![Home Assistant][haversion-shield]][haversion-link]

### Releases <!-- omit from toc -->

[![GitHub Release][releaseversion-shield]][releases-link]\
[![GitHub Pre-Release][prereleaseversion-shield]][releases-link]

### Release Notes <!-- omit from toc -->

**Version 1.0**:

- Private sensor support via per-sensor read keys (free API points when querying your own sensors).
- Subentry layout - one subentry per sensor; automatic v1 -> v2 migration from the built-in integration preserving entity IDs, devices, and long-term-statistics history.
- Cost-aware field selection - only fields backing enabled entities are requested, and static device-info fields are fetched once per day.
- Quality-aware availability - entities go unavailable on `channel_state == 0` ("No PM"), a stale `last_seen`, or `confidence < 50` when both PM channels are reporting (single-channel sensors aren't gated on confidence because there's no second channel to cross-check).
- Account-level **Remaining points** and **Consumption rate** diagnostic sensors (both enabled by default), backed by a daily refresh of `GET /v1/organization`. A persistent repair issue fires when the balance drops below seven days of consumption or the API rejects requests with `PaymentRequiredError`.
- Sensor selection from a map - pick nearby public sensors from a radius-filtered map picker.
- Disabled-by-default derived entities: PM2.5 EPA mass concentration (US EPA piecewise humidity correction) and PM2.5 air quality index (US EPA AQI from the 24-hour average, 2024 NAAQS breakpoints).
- Enabled-by-default diagnostic entities: Confidence, Channel state, Last seen - these surface the values the availability gate uses, so a sensor marked Unavailable can be diagnosed at a glance from its device card. They cost zero extra API points (already fetched on every refresh).
- Disabled-by-default diagnostic entities: Channel flags, PM2.5 ALT, PM2.5 10-minute/30-minute/60-minute/6-hour/24-hour/1-week averages.
- Platinum-tier quality-scale compliance.
- ⚠️ Automatic upgrading from the core v1 schema is a one-way operation.

See [Release History][history] for complete release notes and older versions.

## Table of Contents <!-- omit from toc -->

- [Overview](#overview)
- [Installation](#installation)
  - [Via HACS (Recommended)](#via-hacs-recommended)
  - [Manual](#manual)
- [Configuration](#configuration)
  - [1. Get a PurpleAir API Key](#1-get-a-purpleair-api-key)
  - [2. Add the Integration in Home Assistant](#2-add-the-integration-in-home-assistant)
  - [3. Add Sensors](#3-add-sensors)
  - [Account-Level Diagnostics](#account-level-diagnostics)
- [Sensor Behavior and Calibration](#sensor-behavior-and-calibration)
  - [PM2.5 Mass Concentration](#pm25-mass-concentration)
  - [Rolling Averages](#rolling-averages)
  - [Internal Temperature and Humidity](#internal-temperature-and-humidity)
  - [EPA-Corrected PM2.5 (`PM2.5 EPA Mass Concentration`)](#epa-corrected-pm25-pm25-epa-mass-concentration)
  - [US AQI from 24-Hour PM2.5 (`PM2.5 Air Quality Index`)](#us-aqi-from-24-hour-pm25-pm25-air-quality-index)
  - [Availability Signals](#availability-signals)
  - [API Points and Field Selection](#api-points-and-field-selection)
- [Migration from the Built-in Integration](#migration-from-the-built-in-integration)
  - [Upgrade: Built-in -\> Custom](#upgrade-built-in---custom)
  - [Switch an Existing Sensor to a Read Key](#switch-an-existing-sensor-to-a-read-key)
- [Questions or Issues](#questions-or-issues)
- [Contributing](#contributing)
- [3rd Party Tools](#3rd-party-tools)
- [Credits](#credits)
- [License](#license)

## Overview

**Features beyond Home Assistant's built-in PurpleAir integration**:

- **Private sensor support.** Each subentry can supply its own per-sensor **Read Key**, so the integration can query unlisted private sensors and query self-owned sensors at no API-point cost.
- **Config subentries.** One subentry per sensor (the current HA model) instead of a single config entry holding a list of sensor indices.
- **Sensor selection from a map.** Pick nearby public sensors from a radius-filtered map picker.
- **Cost-aware field selection.** Only fields for *enabled* entities are requested. Static device-info fields are fetched once per day instead of every refresh. See [API points and field selection][api-points-and-field-selection].
- **Quality-aware availability.** Entities are marked unavailable when the sensor reports no PM data (`channel_state == 0`, "No PM"), when it has stopped reporting (`last_seen` older than 10 min), or when both Plantower channels are reporting and disagree too much (`confidence < 50`). Single-channel sensors (PA-I or one channel downgraded) aren't gated on confidence because there's no second channel to cross-check against - on those sensors the displayed Confidence value reflects internal sensor-health checks rather than channel agreement, so values typically sit between 20 and 40 by design and that's not a defect. Confidence, channel state, and last-seen diagnostic entities are all enabled by default so the reason a sensor went unavailable is visible at a glance from the device card.
- **Hardware-aware entities.** The Volatile organic compounds (IAQ) entity is only created for devices whose `hardware` string indicates a BME680/688 gas sensor (PA-II-ZEN and newer). PA-I and original PA-II boards ship a BME280 with no gas-sensing capability, so the integration skips the entity entirely on those boards rather than registering one that would always sit at `unknown` (the API returns `voc: null`, which HA renders as Unknown for measurement entities). Existing installs that already have the entity registered keep it (the gate is bypassed for entities already present in the entity registry).
- **Remaining-points diagnostics.** Account-level **Remaining points** and **Consumption rate** sensors (both enabled by default) plus a persistent repair issue when fewer than seven days of points remain or the API rejects requests with `PaymentRequiredError`.
- **Platinum-tier quality scale.** Full [HA quality-scale][qualityscale-rules-link] platinum tier: `parallel-updates`, `entity-unavailable`, `log-when-unavailable`, `repair-issues`, `reconfiguration-flow`, entity translations, exception translations, >= 95 % test coverage, and more. See [`quality_scale.yaml`][qualityscale].
- **Automatic v1 -> v2 migration.** Existing config entries from the built-in integration are converted to the subentry layout on first load; entity IDs, devices, and history are preserved.

**Why private sensor support matters**:

**PurpleAir uses a points for data access model**, see [PurpleAir Community: API Pricing][purpleair-api-pricing-link] for details. New accounts start with enough points to run for about a month using this integration, before more points may need to be purchased.

**Sensor owners can access data for their own sensors free of charge**, see [PurpleAir community: API points for sensor owners][free-points-link]. To run this integration long-term at no cost for your own sensors, use the **Read Key** that was provided via email during sensor registration.

## Installation

> ⚠️ **Not the built-in PurpleAir integration.** This custom integration shares the `purpleair` domain with the core built-in one. When loaded, Home Assistant's loader picks the custom version over the built-in one and migrates existing config entries to the new integration. The upgrade is automatic and preserves entity IDs and history, but migration is a one-way operation (there's no supported path back to the built-in integration - it can't read the migrated v2 schema). In the **Add Integration** picker this appears as **"PurpleAir (custom)"** to distinguish it from the built-in **"PurpleAir"**.

### Via HACS (Recommended)

1. In HACS, open **Integrations -> ⋮ -> Custom repositories**.
1. Add `https://github.com/ptr727/homeassistant-purpleair` with category **Integration**.
1. Install **PurpleAir** from the HACS list and restart Home Assistant.

### Manual

Copy `custom_components/purpleair/` into your Home Assistant `<config>/custom_components/` directory and restart Home Assistant.

## Configuration

### 1. Get a PurpleAir API Key

- Create a free account at the [PurpleAir Developer Portal][purpleair-developer-link].
- On the [API Keys page][purpleair-keys-link] create an API key.
- On the [Projects page][purpleair-projects-link] buy points as required (not required for using your own sensors).
- Return to the keys page and copy the API key (it looks like a GUID).

### 2. Add the Integration in Home Assistant

**Settings -> Devices & Services -> Add Integration -> PurpleAir** and paste your API key.

### 3. Add Sensors

Each sensor is added as a **subentry** under the integration. Two methods:

- **Map search.** Pick from public sensors near a latitude/longitude/radius.
- **Manual entry.** Enter the sensor **Index** plus optional **Read Key**.
  - The Read Key is **required for private sensors** that are not shown on the public sensor map.
  - The Read Key is **required for no cost API usage** of your own sensors (the Read Key is sent via email during sensor registration). Refer to [PurpleAir community: API points for sensor owners][free-points-link].

### Account-Level Diagnostics

In addition to the per-sensor subentries, the integration registers a single per-config-entry **organization** device (named `<entry-title> organization` - e.g. "PurpleAir organization" for the default integration title) that surfaces account-level information shared across all sensors under the same API key. It backs the **Remaining points** and **Consumption rate** diagnostic sensors (both enabled by default), plus the points-related repair issues. In **Settings -> Devices & Services -> PurpleAir** this device appears under HA's "Devices that don't belong to a sub-entry" heading. That label reads as a defect but is intentional: the organization endpoint is account-scoped (per API key), not per-sensor, so the device deliberately has no subentry parent. The device also disambiguates account-level entities when multiple PurpleAir API keys are configured - without it, entity IDs and friendly names would collide across accounts.

## Sensor Behavior and Calibration

These notes explain why entities report the values they do. The integration takes two different approaches depending on how settled the underlying math is:

- **Widely-adopted, well-specified corrections are implemented in code** as disabled-by-default opt-in entities - specifically the US EPA PM2.5 humidity correction and the US EPA PM2.5 AQI. The formulas are cited below with their source documents.
- **Local, deployment-specific calibrations** (ambient temperature/humidity offsets, per-channel corrections, alternative AQI schemas) remain user-territory - the integration exposes the raw fields and the README shows template-sensor examples for the common cases.

All field semantics below are verified against the [official API documentation][purpleair-api-link].

### PM2.5 Mass Concentration

The `PM2.5 mass concentration` sensor returns the API's `pm2.5` field. On the real-time endpoint this field is **already**:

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

Entities become **unavailable** when any of:

- the sensor's `confidence` score is below 50 % (the two PMS channels disagree too much to trust the average);
- `channel_state` reports **No PM** (no PM sensor detected at all);
- `last_seen` is more than 10 minutes behind the coordinator's `data_timestamp_utc` (the sensor has stopped reporting).

Each transition is logged once at `INFO` under the `custom_components.purpleair` logger.

### API Points and Field Selection

PurpleAir charges API points per **field** per sensor per call. The integration takes two steps to minimize that cost:

**1. Only fetch fields for enabled entities.** Each [`PurpleAirSensorEntityDescription`][sensor] declares its required API fields. At refresh time the coordinator walks the entity registry for the config entry. It unions the `api_fields` of every enabled description. Disabled entities contribute zero API fields to the outgoing request. Enabling or disabling an entity in the UI triggers an immediate refresh so the field set reflects reality on the next cycle.

**2. Static fields are cached for 24 hours.** The API's field catalog mixes values that change every reading (PM2.5, humidity, `confidence`, `last_seen`) with values that only change on firmware updates or user actions (`name`, `hardware`, `model`, `firmware_version`, `latitude`, `longitude`). The coordinator splits them into two sets:

| Set | Fields | Fetch cadence |
| --- | --- | --- |
| `STATIC_DEVICE_FIELDS` | `name`, `hardware`, `model`, `firmware_version`, `latitude`, `longitude` | Once at setup, then every 24 h |
| `AVAILABILITY_FIELDS` | `last_seen`, `confidence`, `channel_state`, `channel_flags` | Every refresh (5 min) |
| Per-entity fields | e.g. `temperature`, `humidity`, `pm2.5`, `pm2.5_24hour` | Every refresh, only for enabled entities |

Reloading the config entry (**Settings -> Devices & Services -> PurpleAir -> ⋮ -> Reload**) forces an immediate static re-fetch - useful after a firmware update or sensor relocation.

**Measured cost** for a default install of **one sensor with the six enabled-by-default entities** (temperature, humidity, pressure, PM1.0/PM2.5/PM10 mass concentrations). Both rows query the same 16 fields (4 availability + 6 default-enabled entity fields + 6 static device fields); the difference is whether the static fields ride along on every refresh or only once per day:

| Scenario | Fields per refresh | Refreshes per day | Field-fetches per day |
| --- | --- | --- | --- |
| Same fields, refetched every cycle (naive) | 16 | 288 | **4,608** |
| This integration (static fields cached 24 h) | 10 + 6 once daily | 288 + 1 | **2,886** (≈ 37 % less) |

The savings here come from the static-cache split alone. A second saving comes from **not** fetching fields for disabled entities: the integration declares 32 unique fields across all entities, but a default install only fetches 16 of them. Enabling every optional entity (PM particle counts, RSSI, uptime, ALT, six rolling averages, diagnostics) raises the per-refresh set to 26 fields; disabling a sensor you aren't using immediately drops its fields out of the next refresh.

Free points are available for sensor owners who use their own sensor's Read Key; see [API points for sensor owners][free-points-link].

The integration tracks remaining points and consumption rate via the [Account-Level Diagnostics][account-level-diagnostics]. It raises a **PurpleAir API points are running low** repair issue when fewer than seven days of points remain at the current consumption rate. New small accounts can hit the threshold soon after install while the consumption rate stabilizes, which is expected. Two ways to clear the warning:

- **Buy more points** at the [PurpleAir Developer dashboard][purpleair-projects-link].
- **Use a per-sensor Read Key** for sensors you own. Queries to your own sensors with their Read Key cost zero points. For new sensors, enter the Read Key when adding (see [3. Add Sensors][add-sensors]). For sensors migrated from the built-in integration that don't yet have a Read Key, see [Switch an Existing Sensor to a Read Key][switch-sensor-to-read-key].

A separate **PurpleAir API points are exhausted** repair issue fires (severity error) if the account runs out of points entirely; it clears automatically on the next successful refresh after points are restored.

## Migration from the Built-in Integration

### Upgrade: Built-in -> Custom

1. Install this custom integration via [HACS][hacs-xyz-link] or by copying `custom_components/purpleair/` into your Home Assistant config directory.
2. Restart Home Assistant. The installation has no effect until HA restarts - integrations are loaded once at startup.
3. On startup, HA's loader prefers the custom integration over the built-in one (they share the `purpleair` domain). Your existing PurpleAir config entry stays in place in `.storage/core.config_entries` and is migrated to the subentry layout. Entity IDs, devices, and long-term statistics are preserved. **You do not need to remove the built-in integration first - it is part of core, not a separate installation.**
4. You will see this warning in the log:

    ```text
    We found a custom integration purpleair which has not been tested by Home Assistant
    ```

    HA emits it for every custom integration and it is not a problem.

If migration fails, the entry is marked `SETUP_ERROR`. Check **Settings -> System -> Repairs** and the log; empty v1 entries raise a targeted repair issue.

### Switch an Existing Sensor to a Read Key

The built-in integration didn't support per-sensor Read Keys, so subentries migrated from it have only the sensor **Index** populated. If you own a sensor, switching it to use a per-sensor Read Key makes its API queries free. See [PurpleAir community: API points for sensor owners][free-points-link]. This is the recommended remediation when the [low-points repair issue][api-points-and-field-selection] fires on a small account.

In **Settings -> Devices & Services -> PurpleAir**, click ⋮ next to the sensor -> **Configure**, then enter the sensor's Read Key. The integration validates the key against PurpleAir before saving and reloads on success - long-term-statistics history, entity IDs, and devices are preserved (only the sensor's API authentication changes). The same flow can clear an existing Read Key by leaving the field blank, or replace one that's been rotated.

The Read Key can also be added at sensor-add time for new sensors. See [3. Add Sensors][add-sensors].

## Questions or Issues

- **Bug reports**:
  - This repository takes bug reports only. See [`CONTRIBUTING.md`][contributing] for what a report needs.
  - Check the existing [Issues][issues-link] tracker for known problems.
  - If the issue is unique and a bug, file it in [Issues][issues-link], and include all pertinent steps to reproduce the issue.
  - Attach a debug log to the report. Open **Settings -> Devices & services**, select this integration, and select **Enable debug logging** in its three-dot menu. Reproduce the issue, select **Disable debug logging** in the same menu, and download the log. The log can hold sensor names, locations, and Read Keys, and your PurpleAir organization name. Remove private details before you post it.
  - Attach the diagnostics file too, from **Download diagnostics** in the menu of the PurpleAir entry on the same page. Your API key is redacted in it, and sensor names are not. Version 1.0.213 and earlier also leave every `sensor_read_key` you entered in it, so remove those values before you post it.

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
- [pytest-homeassistant-custom-component][pytest-homeassistant-custom-component-link]: Test harness for Home Assistant custom integrations.
- [Qodo][qodo-link]: AI code review service.
- [ruff][ruff-link]: Python linter and formatter.
- [ShellCheck][shellcheck-link]: Shell script linter.
- [shfmt][shfmt-link]: Shell script formatter.
- [uv][uv-link]: Python package and project manager.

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
[epa-corrected-pm25]: #epa-corrected-pm25-pm25-epa-mass-concentration
[switch-sensor-to-read-key]: #switch-an-existing-sensor-to-a-read-key

<!-- Shields -->

[buildstatus-shield]: https://img.shields.io/github/actions/workflow/status/ptr727/homeassistant-purpleair/publish-release.yml?event=schedule&logo=github&label=Build%20Status
[coverage-shield]: https://img.shields.io/codecov/c/github/ptr727/homeassistant-purpleair?logo=codecov&label=Coverage
[hacs-shield]: https://img.shields.io/badge/HACS-Custom-41BDF5.svg?logo=homeassistantcommunitystore&label=HACS
[haversion-shield]: https://img.shields.io/badge/Home_Assistant-2026.10.0%2B-41BDF5?logo=homeassistant
[lastcommit-shield]: https://img.shields.io/github/last-commit/ptr727/homeassistant-purpleair?logo=github&label=Last%20Commit
[license-shield]: https://img.shields.io/github/license/ptr727/homeassistant-purpleair?label=License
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
[qualityscale]: ./custom_components/purpleair/quality_scale.yaml
[ruff-config]: ./.ruff.toml
[sensor]: ./custom_components/purpleair/sensor.py
[workflow]: ./WORKFLOW.md

<!-- External -->

[actionlint-link]: https://github.com/rhysd/actionlint
[airnow-aqi-link]: https://www.airnow.gov/aqi/aqi-basics/
[codecov-link]: https://about.codecov.io/
[coderabbit-link]: https://www.coderabbit.ai/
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
[hacs-link]: https://github.com/hacs/integration
[hacs-xyz-link]: https://hacs.xyz/
[hassfest-link]: https://github.com/home-assistant/actions
[haversion-link]: https://www.home-assistant.io/blog/categories/release-notes/
[home-assistant-link]: https://www.home-assistant.io/
[jq-link]: https://jqlang.org/
[markdownlint-cli2-link]: https://github.com/DavidAnson/markdownlint-cli2
[mypy-link]: https://mypy-lang.org/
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
[pytest-homeassistant-custom-component-link]: https://github.com/MatthewFlamm/pytest-homeassistant-custom-component
[pytest-link]: https://docs.pytest.org/
[qodo-link]: https://www.qodo.ai/
[qualityscale-rules-link]: https://developers.home-assistant.io/docs/core/integration-quality-scale/rules/
[ruff-link]: https://docs.astral.sh/ruff/
[shellcheck-link]: https://www.shellcheck.net/
[shfmt-link]: https://github.com/mvdan/sh
[uv-link]: https://docs.astral.sh/uv/
