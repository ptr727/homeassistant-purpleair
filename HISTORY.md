# homeassistant-purpleair

A Home Assistant custom integration for PurpleAir air-quality sensors.

## Release History

- **Version 2.0**:
  - **Breaking**: the integration domain is `ptr727_purpleair` instead of `purpleair`. The community store accepts only domains that Home Assistant itself does not use.
    - Version 2.0 does not take over a version 1.0 install. Remove version 1.0, then add your API key and sensors again, see [Move From Version 1.0](./README.md#move-from-version-10).
    - Version 1.0 does not load with version 2.0 of the library. A new install of version 1.0 gets that library, and so does Home Assistant OS or a container when you update Home Assistant Core. The move steps cover that case.
    - Most default entity IDs stay the same, so automations and dashboards that use them keep working. Custom entity IDs, names, areas, and enabled or disabled entities have to be set again. An entity with the same entity ID as before continues its history.
    - Check the entity IDs of the organization and VOC sensors if version 1.0 took over your settings from the built-in integration. Those can change. Those of the organization sensors also change if the title of your version 1.0 entry was an email address.
    - The built-in integration can fail to load after the move, because replacing version 1.0 of the library removes files it needs. The README says how to repair it.
  - **Breaking**: settings are not imported from the built-in integration. Version 1.0 took over its entry, and version 2.0 never reads or changes its entries, devices, or entities.
  - Listed in the Home Assistant Marketplace. Search for **PurpleAir (custom)** there to install it.
  - Runs beside Home Assistant's built-in PurpleAir integration. Version 1.0 replaced it. The [README](./README.md) compares the two.
  - **Breaking**: Home Assistant 2026.11 is the minimum version. It is the first release with the Marketplace.
  - Requires `ptr727-aiopurpleair` 2.0, whose import package is `ptr727_aiopurpleair`. Version 1.0 of the library used the same folder as the `aiopurpleair` library of the built-in integration, so only one of them could work.
  - The logger is `custom_components.ptr727_purpleair`, and the release file is `ptr727_purpleair.zip`. Update any `logger:` setting that names the old one.
  - The setup forms hide the API key and the sensor read keys.
  - Fixed an email address becoming the entry title, and so part of the entity IDs of the organization sensors. PurpleAir can return one as the organization name. If your entry has one, rename the entry and those entity IDs.
  - Fixed re-authentication refusing a new API key. A key that replaces a revoked one is now accepted, and the sensors are kept.
  - Fixed clearing a sensor read key. Leaving the field blank kept the old key.
  - Fixed a sensor added right after another one staying unavailable for up to 5 minutes. A sensor or setting changed while the integration loads now takes effect at once.
  - Fixed one sensor with an empty last seen time, channel state, or channel flags making every sensor unavailable. The fix is in version 2.0.8 of the library, which is now the minimum.
  - Fixed the entity IDs of a sensor whose data is still missing when it is added. They used the name of the service, such as `sensor.purpleair_temperature`, instead of the name of the sensor.
  - A sensor's name, model, and firmware version on its device page now update within a day instead of only after a restart or reload.
  - **Confidence**, **Channel state**, **Channel flags**, and **Last seen** stay available while PurpleAir returns the sensor, so they show why other entities are unavailable.
  - An unavailable entity now logs again when the sensor gives a new reason. An entity that a failed request makes unavailable now names the request as the reason.
  - The README no longer says that a sensor's Read Key makes its queries free. PurpleAir says that your own sensors use points too, and that sensor owners can ask it for free points.
  - The README covers requirements, every entity, known limitations, troubleshooting, and removal.

- **Version 1.0**:
  - Requires Home Assistant 2026.10.0 or newer.
  - New services use the PurpleAir organization name as their service title (e.g. *Acme Corp* instead of *PurpleAir* / *PurpleAir (1)*) so multi-key installs stay legible at a glance. Falls back to the numbered default when the organization lookup is unavailable.
  - Private sensor support via per-sensor read keys.
  - Subentry layout, with one subentry per sensor. Entries from the built-in integration are imported automatically, preserving entity IDs, devices, and long-term-statistics history.
  - Cost-aware field selection - only fields backing enabled entities are requested, and static device-info fields are fetched once per day. Roughly 37 % fewer field-fetches per day than a naive implementation for a default install.
  - Quality-aware availability - entities go unavailable on `channel_state == 0` ("No PM"), a stale `last_seen`, or `confidence < 50` when both PM channels are reporting (single-channel sensors aren't gated on confidence because there's no second channel to cross-check).
  - Account-level **Remaining points** and **Consumption rate** diagnostic sensors (both enabled by default), backed by a daily refresh of `GET /v1/organization`. A persistent repair issue fires when the balance drops below seven days of consumption or the API rejects requests with `PaymentRequiredError`.
  - Typed config-flow & coordinator errors - the integration matches on `aiopurpleair`'s typed exception subclasses (`InvalidDataReadKeyError`, `ApiKeyTypeMismatchError`, `ApiDisabledError`, `PaymentRequiredError`, ...) instead of `str(err)` substrings.
  - Auto-reconciled entity defaults on upgrade - entities whose description default has flipped from disabled-to-enabled (e.g. **Confidence**, **Channel state**, **Last seen**, **Consumption rate**) come on automatically on the next HA startup. User-explicit disables are preserved.
  - Fixed **Last seen** stuck at "Unavailable".
  - Hardware-aware VOC - the **Volatile organic compounds (IAQ)** entity is only created on devices whose hardware reports a BME680/688 gas sensor (PA-II-ZEN and newer). PA-I and original PA-II don't get the entity. Pre-existing entity-registry rows are preserved on upgrade.
  - Sensor selection from a map - pick nearby public sensors from a radius-filtered map picker.
  - Disabled-by-default derived entities: PM2.5 EPA mass concentration (US EPA piecewise humidity correction) and PM2.5 air quality index (US EPA AQI from the 24-hour average, 2024 NAAQS breakpoints).
  - Enabled-by-default diagnostic entities: Confidence, Channel state, Last seen - these surface the values the availability gate uses, so a sensor marked Unavailable can be diagnosed at a glance from its device card. They cost zero extra API points (already fetched on every refresh).
  - Disabled-by-default diagnostic entities: Channel flags, PM2.5 ALT, PM2.5 10-minute/30-minute/60-minute/6-hour/24-hour/1-week averages.
  - Clear config-flow errors - WRITE API keys, disabled keys, and wrong per-sensor read keys each surface a targeted error on the right field.
  - Platinum-tier quality-scale compliance.
