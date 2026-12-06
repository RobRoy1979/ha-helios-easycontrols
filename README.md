# Helios easyControls for Home Assistant

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5)](https://hacs.xyz/docs/faq/custom_repositories/)
[![CI](https://github.com/robroy1979/ha-helios-easycontrols/actions/workflows/ci.yml/badge.svg)](https://github.com/robroy1979/ha-helios-easycontrols/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/robroy1979/ha-helios-easycontrols)](https://github.com/robroy1979/ha-helios-easycontrols/releases)
[![License: BUSL-1.1](https://img.shields.io/badge/license-BUSL--1.1-blue)](LICENSE)

Local control of **Helios KWL** heat-recovery ventilation units (easyControls 2.x
controllers) in Home Assistant, over the controller's **Modbus-TCP** interface. No
cloud account, no internet: everything happens on your own network.

* **Local only.** The integration speaks the controller's Modbus-TCP protocol
  (port 502, no password) directly on your network.
* **Finds the fan itself.** DHCP discovery usually makes adding it a one-click job.
* **The fan as a real device.** A ventilation fan entity with percentage and speed,
  automatic/manual mode, party and quiet programs, a holiday program, all the
  temperatures, fan speeds, filter and operating-time statistics, and external
  humidity/CO2/VOC sensors — each named as you named it in the controller.
* **Changes are confirmed.** A write is read back and compared, so the entity only
  shows a new state once the controller has taken it over.
* **Tells you when something is wrong.** Error, warning and filter states, plus
  repair notices for a drifted clock and a fan that stopped answering.

## Supported devices

| Device | Notes |
|---|---|
| Helios KWL units with an **easyControls 2.x** controller | Tested on a KWL EC 300 W R with easyControls 2.26. |

**Modbus-TCP must be enabled in the controller's web interface** (the one you reach at
port 80 with a password); the integration then talks to port 502, which needs no
password. A fan you set up once keeps working when it gets a new address: the
integration follows it via DHCP.

**easyControls 3.0 controllers are not supported** — they use a register-based Modbus
protocol instead of the variable-based one of 2.x. See
[Known limitations](#known-limitations).

## Installation

Home Assistant 2026.10 or newer is required.

### A — HACS

1. HACS → ⋮ → **Custom repositories** → add `https://github.com/robroy1979/ha-helios-easycontrols`
   with the type **Integration**.
2. Search for **Helios easyControls** in HACS and download it.
3. Restart Home Assistant.

### B — Manually, without HACS

1. Download **`helios_easycontrols.zip`** from the
   [latest release](https://github.com/robroy1979/ha-helios-easycontrols/releases/latest).
2. In your Home Assistant configuration folder (the one that contains
   `configuration.yaml`), create the folder `custom_components/helios_easycontrols`
   and extract the zip **into** it, so that
   `custom_components/helios_easycontrols/manifest.json` exists. Any of these works:
   * **Studio Code Server** or **File editor** add-on: create the folder and upload
     the files extracted on your computer.
   * **Samba share** add-on: open `\\homeassistant\config` from your computer and copy
     the extracted files into the folder.
   * **Terminal & SSH** add-on:
     ```bash
     mkdir -p /config/custom_components/helios_easycontrols && cd /config/custom_components/helios_easycontrols
     wget -O helios_easycontrols.zip https://github.com/robroy1979/ha-helios-easycontrols/releases/latest/download/helios_easycontrols.zip
     unzip -o helios_easycontrols.zip && rm helios_easycontrols.zip
     ```
3. Restart Home Assistant.

The release zip contains everything, including the `pyeasycontrols` protocol library,
so it also works on installations without internet access.

### C — From source

```bash
git clone https://github.com/robroy1979/ha-helios-easycontrols && cd ha-helios-easycontrols
pip install --user -e lib/pyeasycontrols
python3 scripts/package.py          # builds build/helios_easycontrols with the library bundled
cp -r build/helios_easycontrols /path/to/config/custom_components/
```

## Setup

Settings → Devices & services → **Add integration** → **Helios easyControls**.

* **Automatic (DHCP discovery).** A few seconds after Home Assistant starts (or after
  the fan joins the network), a discovered fan appears on the *Discovered* card: it
  shows the model and the address it found, and you only confirm. This needs Home
  Assistant to see the DHCP traffic of your network.
* **Manual.** Enter the fan's address yourself:

| Field | Description |
|---|---|
| Host or IP address | The IP address or host name of the fan's easyControls controller. |
| Port | The Modbus-TCP port of the controller; 502 is the standard. |

Home Assistant connects, reads the fan's identity (model, MAC address, serial number,
software version) and creates the device. If the address is wrong, or the device there
is not an easyControls controller, or it does not answer in time, the form says so.

### Options

Integration card → **Configure**:

| Option | Default | Description |
|---|---|---|
| Scan interval (seconds) | 30 | How often the fan is read (15–300). The controller answers slowly, so do not go below 15. |
| Slow refresh every (cycles) | 10 | Read the slow variables (settings, statistics, filter, external sensors) every N-th coordinator cycle (1–60). |

### Reconfigure

Integration card → **Reconfigure** changes the address. It only works while the **same
fan** (same MAC address) answers at the new address; otherwise Home Assistant refuses,
because an entry belongs to one device.

## Devices and entities

One device per fan. Entities marked *off* are disabled by default; enable them on the
device page. Optional sensors (heater duct sensors T5/T6/T7, external
humidity/temperature/CO2/VOC sensors) only get entities when the first read shows they
are fitted; external sensors keep the names you gave them in the controller.

**Fan**

| Entity | Type | Notes |
|---|---|---|
| Ventilation | fan | On/off, percentage (25/50/75/100 % = the controller's 4 stages), presets: Automatic, Manual, Party mode, Quiet mode. Turning off needs the controller's minimum fan stage to be 0; otherwise the fan explains why. |

**Select**

| Entity | Type | Notes |
|---|---|---|
| Operating mode | select | Automatic / Manual. |
| Humidity control | select | Off / Stepped / Stepless. Only when a humidity sensor is fitted. |
| CO2 control | select | Off / Stepped / Stepless. Only when a CO2 sensor is fitted. |
| VOC control | select | Off / Stepped / Stepless. Only when a VOC sensor is fitted. |

**Sensors**

| Entity | Type | Unit | Notes |
|---|---|---|---|
| Outdoor air temperature | sensor | °C | |
| Supply air temperature | sensor | °C | |
| Exhaust air temperature | sensor | °C | Air leaving the building. |
| Extract air temperature | sensor | °C | Air coming from the rooms. |
| Pre-heater temperature (T5) | sensor | °C | Only when fitted. |
| After-heater temperature (T6) | sensor | °C | Only when fitted. |
| After-heater coil temperature (T7) | sensor | °C | Only when fitted. |
| Fan speed | sensor | % | |
| Supply fan speed | sensor | rpm | |
| Extract fan speed | sensor | rpm | |
| Heat recovery efficiency | sensor | % | Computed; unknown when the air is too cold for it to mean anything. |
| Party mode remaining time | sensor | min | |
| Quiet mode remaining time | sensor | min | |
| Time until filter change | sensor | days | |
| Supply fan operating time | sensor | h | Diagnostic. |
| Extract fan operating time | sensor | h | Diagnostic. |
| Pre-heater operating time | sensor | h | Diagnostic, *off*. |
| After-heater operating time | sensor | h | Diagnostic, *off*. |
| Error count | sensor | – | Diagnostic; the `active_bits` attribute lists the set bit indexes (see below). |
| Warning count | sensor | – | Diagnostic; same `active_bits` attribute. |
| Info count | sensor | – | Diagnostic; same `active_bits` attribute. |
| Holiday program | sensor | – | Off / Interval / Constant. |
| External humidity / temperature / CO2 / VOC sensor *n* | sensor | % / °C / ppm / ppm | Only the fitted ones; named after the controller's sensor names when set. |

**Binary sensors**

| Entity | Type | Notes |
|---|---|---|
| Error | binary sensor | On while any error bit is set (problem class). |
| Warning | binary sensor | On while any warning bit is set (problem class). |
| Filter change due | binary sensor | On when the remaining filter time has run out — the same notice the controller's web interface shows. |

**Switches**

| Entity | Type | Notes |
|---|---|---|
| Party mode | switch | Starts/stops the party program. |
| Quiet mode | switch | Starts/stops the quiet program. |
| Pre-heater | switch | Configuration entity. |

**Numbers** (all configuration entities)

| Entity | Type | Range | Notes |
|---|---|---|---|
| Party duration | number | 5–180 min | |
| Party fan stage | number | 0–4 | |
| Quiet duration | number | 5–180 min | |
| Quiet fan stage | number | 0–4 | |
| Comfort temperature | number | 10–25 °C | |
| Bypass room temperature | number | 10–40 °C | *off*; installation parameter. |
| Bypass minimum outdoor temperature | number | 5–20 °C | *off*; installation parameter. |
| Humidity set point | number | 20–80 % | Only when a humidity sensor is fitted. |
| CO2 set point | number | 300–2000 ppm | Only when a CO2 sensor is fitted. |
| VOC set point | number | 300–2000 ppm | Only when a VOC sensor is fitted. |
| Filter change interval | number | 0–12 months | *off*; installation parameter. |

**Buttons**

| Entity | Type | Notes |
|---|---|---|
| Clear error | button | Clears the last error in the controller (the same as the web interface's button). |
| Sync clock | button | Sets the fan's clock to the current Home Assistant time; the automatic summer/winter changeover setting is left as it is. |

## Faults, warnings and info bits

The controller counts active errors, warnings and infos, and exposes each group as a
bit string. The integration's count sensors carry the set bits as their `active_bits`
attribute; the **rightmost bit is index 0**, which is the **web interface's number 1**
(the controller's status page numbers from 1 and counts from the right).

**Errors (32 bits)** — taken from the controller's own status text table
(`err_<lang>.xml`, firmware 2.26):

| Index | Web no. | Meaning |
|---|---|---|
| 0 | 1 | Supply air fan speed error (outdoor air side) |
| 1 | 2 | Extract air fan speed error |
| 3 | 4 | SD card error while writing the EEPROM data (flash ring buffer full) |
| 4 | 5 | Bus over-current |
| 6 | 7 | Base unit: zero-crossing error of the pre-heater (VHZ) |
| 7 | 8 | Extension module (VHZ): zero-crossing error |
| 8 | 9 | Extension module (NHZ): zero-crossing error |
| 9 | 10 | Base unit: T1 outdoor air sensor missing or cable break |
| 10 | 11 | Base unit: T2 supply air sensor missing or cable break |
| 11 | 12 | Base unit: T3 extract air sensor missing or cable break |
| 12 | 13 | Base unit: T4 exhaust air sensor missing or cable break |
| 13 | 14 | Base unit: T1 outdoor air sensor short circuit |
| 14 | 15 | Base unit: T2 supply air sensor short circuit |
| 15 | 16 | Base unit: T3 extract air sensor short circuit |
| 16 | 17 | Base unit: T4 exhaust air sensor short circuit |
| 17 | 18 | Extension module configured as VHZ but missing or failed |
| 18 | 19 | Extension module configured as NHZ but missing or failed |
| 19 | 20 | Extension module (VHZ): T5 duct sensor (outdoor air) missing or cable break |
| 20 | 21 | Extension module (NHZ): T6 duct sensor (supply air) missing or cable break |
| 21 | 22 | Extension module (NHZ): T7 sensor (hot-water return) missing or cable break |
| 22 | 23 | Extension module (VHZ): T5 duct sensor (outdoor air) short circuit |
| 23 | 24 | Extension module (NHZ): T6 duct sensor (supply air) short circuit |
| 24 | 25 | Extension module (NHZ): T7 sensor (hot-water return) short circuit |
| 25 | 26 | Extension module (VHZ): automatic safety limiter |
| 26 | 27 | Extension module (VHZ): manual safety limiter |
| 27 | 28 | Extension module (NHZ): automatic safety limiter |
| 28 | 29 | Extension module (NHZ): manual safety limiter |
| 29 | 30 | Extension module (NHZ): frost protection, hot-water return too cold |
| 30 | 31 | Extension module (NHZ): frost protection, hot-water supply air too cold |
| 31 | 32 | Base unit: frost protection, external hot-water register supply air below 5 °C |

**Warnings (8 bits)**

| Index | Web no. | Meaning |
|---|---|---|
| 0 | 1 | Internal humidity sensor missing or not sending data |

**Infos (8 bits)**

| Index | Web no. | Meaning |
|---|---|---|
| 0 | 1 | Filter change |
| 1 | 2 | Frost protection of the heat exchanger |
| 3 | 4 | Bus component lost |

Unused bits are left out of the tables. The controller's status flags variable
(`v01306`) only switches page panels in the web interface and is not exposed.

## Actions

| Action | Description |
|---|---|
| `helios_easycontrols.start_party` | Target: a fan entity. `duration` (5–180 min) and `fan_stage` (0–4); both keep the controller's current value when left out. |
| `helios_easycontrols.start_quiet` | Target: a fan entity. Same fields as `start_party`. |
| `helios_easycontrols.set_holiday` | Target: a fan entity. `mode` (Off / Interval / Constant, required), `start_date`, `end_date`, `fan_stage` (1–4), `interval_hours` (1–24), `on_minutes` (5–300). Interval mode needs `interval_hours` and `on_minutes`; the date modes need their dates. |

## Automation examples

Entity IDs depend on your device name; the examples assume English names and a device
whose entities are `fan.<device>`, `sensor.<device>_…` and so on.

**Party mode when you get home**

```yaml
triggers:
  - trigger: state
    entity_id: device_tracker.your_phone
    to: "home"
actions:
  - action: helios_easycontrols.start_party
    target:
      entity_id: fan.kwl_ec_300w_r
    data:
      duration: 60
```

**A holiday program for the next trip** (programmed at 20:00, running in five days
for one week)

```yaml
triggers:
  - trigger: time
    at: "20:00:00"
actions:
  - action: helios_easycontrols.set_holiday
    target:
      entity_id: fan.kwl_ec_300w_r
    data:
      mode: interval
      start_date: "{{ (now() + timedelta(days=5)).date() }}"
      end_date: "{{ (now() + timedelta(days=12)).date() }}"
      fan_stage: 1
      interval_hours: 2
      on_minutes: 60
```

**Get notified when the fan reports an error**

```yaml
triggers:
  - trigger: state
    entity_id: binary_sensor.kwl_ec_300w_r_error
    to: "on"
actions:
  - action: notify.notify
    data:
      message: >-
        The ventilation fan reports an error. The set bits are:
        {{ state_attr('sensor.kwl_ec_300w_r_error_count', 'active_bits') }}
```

**A reminder when the filter is due**

```yaml
triggers:
  - trigger: state
    entity_id: binary_sensor.kwl_ec_300w_r_filter_change_due
    to: "on"
actions:
  - action: notify.notify
    data:
      message: "The ventilation fan needs a filter change."
```

## How data is updated

The fan is read every **30 seconds** (configurable from 15 to 300 s). Each read is
strictly sequential — the controller's request register is shared by every client —
and one variable takes about a quarter of a second, so the variables are split into
two groups:

* **Fast** variables are read on **every** cycle: operating mode, fan stage and
  percentage, party/quiet state and remaining time, holiday program, error/warning/
  info counts, the four temperatures and the two fan speeds.
* **Slow** variables are read every **10th** cycle (configurable): settings,
  demand-control set points, party/quiet parameters, filter, operating-time
  statistics and the external sensor values.

A write (fan speed, a switch, a number, an action) is followed by a **targeted
refresh**: only the variables the change can affect are read back right away, so the
entity shows the new state at once without waiting for the next full cycle. The
controller answers slowly and occasionally another client (its web interface, say)
uses the shared register between two requests; the integration notices this — the
answer must carry the requested variable's name — and retries.

## Known limitations

* **easyControls 3.0 is not supported.** It speaks a register-based Modbus protocol
  instead of the variable-based one of 2.x; only 2.x controllers are covered.
* **The fault/warning/info bit meanings come from firmware 2.26's web interface**
  (its status text table). The Modbus documentation does not list them; if a future
  firmware adds or changes bits, the tables above may need updating.
* **The filter notice follows the remaining filter time**, not the controller's
  filter-change flag: on the test fan the web interface showed "Filter change" while
  the flag variable was still 0. The integration tracks the same variable as the web
  interface.
* **Turning the fan off needs the controller's minimum fan stage to be 0.** If it is
  set higher, the fan refuses to switch off and tells you so; lower the minimum stage
  on the easyControls web interface first.
* **The pairing of external sensor names with their value slots** was taken from the
  protocol document's slot order and not verified on a real device with fitted
  sensors.
* **DHCP discovery and following a changed address** need Home Assistant to see the
  DHCP traffic of your network. If it cannot, add the fan by address and use
  **Reconfigure** after an address change, or give the fan a fixed address.

## Troubleshooting

| Problem | What to check |
|---|---|
| *Could not connect to the fan at this address* | The fan is powered and on the same network; no firewall or VLAN rule blocks **TCP 502** between Home Assistant and the fan; **Modbus-TCP is enabled in the controller's web interface**. `nc -vz <address> 502` in the Terminal add-on should connect. |
| *The fan did not answer in time* | The controller answers slowly (~250 ms per variable); try again, and check the network connection if it keeps happening. |
| Values look wrong or stale | The slow variables update every 10th cycle; wait a cycle or two. Then: integration card → ⋮ → **Enable debug logging**, reproduce the problem, disable it and attach the log, together with the **Download diagnostics** file, to an [issue](https://github.com/robroy1979/ha-helios-easycontrols/issues). The diagnostics redact the host, the MAC address and the serial number. |
| *The ventilation fan's clock has drifted* (repair issue) | The fan's clock differs from Home Assistant's by more than 5 minutes, so the holiday program and other time-based things run at the wrong times. Open the issue and use its **Fix** button to set the fan's clock; or press the **Sync clock** button. |
| *The ventilation fan cannot be reached* (repair issue) | Raised after a full hour without a successful update. Check power, the network cable, the address in the integration settings, and that Modbus-TCP is enabled in the easyControls web interface. The issue clears itself when the fan answers again. |

Debug logging can also be enabled in `configuration.yaml`:

```yaml
logger:
  logs:
    custom_components.helios_easycontrols: debug
    pyeasycontrols: debug
```

## Removal

1. Settings → Devices & services → **Helios easyControls** → ⋮ → **Delete**.
2. Remove the integration in HACS, or delete the folder
   `custom_components/helios_easycontrols`, and restart Home Assistant.

## Contributing

Bug reports and pull requests are welcome. The quality gates run from the
repository root:

```bash
make check      # ruff check + ruff format, mypy --strict, pytest with coverage
make package    # build the release zip with the library bundled
```

## License

This project is **source-available** under the
[Business Source License 1.1](LICENSE). The additional use grant lets anyone use the
software, in production, to monitor and control ventilation systems they own or
operate — at home or in business premises — and modify it for that purpose; offering
it to third parties as part of a commercial product or service (for example bundling
it with ventilation units, controllers or installation services) needs a separate
commercial license from the author. Each version becomes open source under the Apache
License 2.0 four years after it is published.

## Disclaimer

This is an independent project. It is not made, endorsed or supported by Helios
Ventilatoren. Helios and KWL are trademarks of their respective owners. You are
responsible for how you operate your own ventilation system.

---

## Magyar összefoglaló

Ez a Home Assistant-integráció a **Helios KWL hővisszanyerős szellőztetőket**
(easyControls 2.x vezérlővel) kezeli, teljesen helyben: Modbus-TCP-n (502-es port,
jelszó nélkül), felhő és internet nélkül. Előbb a vezérlő webes felületén
**engedélyezni kell a Modbus-TCP-t**. Telepítés HACS-ból egyéni tárolóként
(`https://github.com/robroy1979/ha-helios-easycontrols`), vagy kézzel: a kiadás
`helios_easycontrols.zip` fájlját a `config/custom_components/helios_easycontrols`
mappába kell kicsomagolni, majd a Home Assistantot újraindítani. A szellőztetőt a Home
Assistant a hálózaton magától megtalálja (DHCP), vagy felvehető kézzel, IP-címmel:
Beállítások → Eszközök és szolgáltatások → Integráció hozzáadása → *Helios
easyControls*. Megjelenik a ventilátor (fokozat, üzemmód, party és csendes üzem), az
összes hőmérséklet és fordulatszám, a szűrő- és üzemidő-adatok, valamint a bekötött
külső pára-, hőmérséklet-, CO2- és VOC-érzékelők a vezérlőben adott nevükkel. A hiba,
a figyelmeztetés és a szűrőcsere saját entitást kap, az elcsúszott óráról és a
tartósan elérhetetlen szellőztetőről pedig javítási értesítés jön. Kérdéssel és
hibabejelentéssel a repó [Issues](https://github.com/robroy1979/ha-helios-easycontrols/issues)
oldalán lehet jelentkezni.
