# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/). The protocol library `pyeasycontrols`
is versioned separately (tags `lib-v*`).

## [0.1.0] - 2026-12-07

First release.

### Added

#### Setup and discovery

- Automatic setup through DHCP discovery of the Helios controller, with a
  confirmation step showing the model and address; manual setup by host and
  port (Modbus-TCP, no password needed).
- The integration finds the controller again after its address changes, and a
  reconfigure flow moves the entry to a new address after checking that it is
  the same unit.
- Options: polling interval (15–300 s, default 30 s) and how often the slow
  settings, statistics and external sensor names refresh.
- One device per controller with model, MAC address, serial number and
  software version, linking to the controller's web interface. The order
  number appears in the diagnostics download.

#### Sensors

- Outdoor, supply, exhaust and extract air temperature; the optional T5/T6/T7
  heater sensors when fitted.
- Fan speed (%), supply and extract fan speed (rpm) and a computed heat
  recovery efficiency.
- Party and quiet remaining time, remaining filter days, fan and heater
  operating times (diagnostic).
- External humidity, temperature, CO2 and VOC sensors 1–8, named with the
  names stored in the controller; only fitted sensors get entities.
- Error, warning and info counters (diagnostic, active bit indexes as an
  attribute) and the holiday program state.
- Binary sensors: Error and Warning (problem class) and Filter change due.

#### Controls

- Ventilation fan with 4 speeds (percent or stage), `auto`, `manual`,
  `party` and `quiet` presets; switching off only when the controller
  allows it.
- Operating mode (auto/manual) and humidity/CO2/VOC demand control (off,
  stepped, stepless) when the matching sensor is fitted.
- Party mode, quiet mode and pre-heater switches.
- Numbers for party/quiet duration and stage, comfort temperature, bypass
  room/outdoor temperature, demand-control set points and the filter interval.
- Buttons: Clear error and Sync clock (sets the controller clock to the Home
  Assistant time).

#### Services

- Entity-targeted `start_party` and `start_quiet` (duration, optional fan
  stage) and `set_holiday` (mode, start and end date, fan stage, interval
  hours, on minutes), with translated errors for invalid input.

#### Repair notices

- A fixable issue when the controller clock drifts more than 5 minutes away
  from Home Assistant's time, with a one-click clock sync.
- An issue when the controller stays unreachable for a full hour of update
  failures; it is removed when the connection returns.

#### Diagnostics

- A diagnostics download with the raw controller values; MAC address, serial
  number and host are redacted.

#### Translations

- English and Hungarian.

## [lib 0.1.0] - 2026-12-07

- `EasyControlsClient`: typed async Modbus-TCP client for the easyControls
  text-variable protocol — serialised requests with a per-request timeout and
  automatic reconnect, response-name verification with retries, writes checked
  against the variable catalogue and verified by reading the value back.
- Variable catalogue (name, type, range, writability) and typed models
  (`DeviceInfo`, `Snapshot`) with high-level operations for the fan stage,
  operating mode, party/quiet timers, the holiday program, error clearing and
  clock sync.
- `pyeasycontrols.testing.FakeEasyControls`: an asyncio Modbus-TCP simulator
  of the controller, with fault injection and a call log, for tests and
  development.