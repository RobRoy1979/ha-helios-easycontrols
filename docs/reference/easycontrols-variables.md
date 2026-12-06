# Helios easyControls 2.x – Modbus-TCP variable reference

Our own summary of the manufacturer's "Modbus Gateway TCP/IP – easyControls" function
description (document 82269, chapter 4), checked against a KWL EC 300 W R with
easyControls 2.26 on 2026-12-04. Where the device and the document disagree, the
device wins and the difference is noted here.

## Transport (verified on the device)

- Modbus-TCP, port **502**, unit id **180**.
- Every value is an ASCII string, exchanged through the holding registers starting at
  register **1** (pymodbus-style 0-based address 1, i.e. the Modbus PDU address is `0x0001`).
- **Read** a variable:
  1. FC16 (write multiple registers) at address 1: the variable name, e.g. `v00104`,
     followed by a NUL byte, padded with NUL to an even length (one register = 2 bytes,
     big-endian byte order inside the register = plain string order).
  2. FC03 (read holding registers) at address 1, `count` registers (see the table; reading
     more registers than needed is harmless, the payload is NUL-terminated).
  3. The answer is `vNNNNN=<value>` followed by NULs. The answer **must** start with the
     requested name; anything else means another client changed the request register in
     between (the register is shared by all clients) and the read has to be repeated.
- **Write** a variable: FC16 at address 1 with `vNNNNN=<value>` + NUL, padded to the
  `count` of the variable (exact register count, per the manufacturer). The device answers
  with a normal FC16 response. Reading address 1 right after a write returns the written
  string; to confirm the new value, read the variable again (steps 1–2).
- One read (FC16 + FC03) takes **~250 ms** on the device; occasionally 500–720 ms.
  Requests must be strictly sequential: one connection, one outstanding request.
- Values that are not available read as `-` (sensors not fitted; documented as
  "if value >= 9999 then `-`").
- Some variables answer with an empty register block (all NUL, no `vNNNNN=` prefix) on
  this firmware: `v01120`, `v02013`, `v02014`. Treat that as "not supported".
- Text values are URL-encoded (`KWL%20FTF%20AD1`).
- Exception responses (function code | 0x80) are possible and must be mapped to errors.

## Variables

Access: R = read, W = write, RW = both. `count` = registers to use (write needs exactly
this many). "Ex." = example value read from the test device.

### Identity and system

| Var | Access | count | Meaning | Format / range | Ex. |
|---|---|---|---|---|---|
| v00000 | RW | 20 | Article description (model) | text | `KWL EC 300W R` |
| v00001 | RW | 12 | Order number / product file | text | `04232003.hGP` |
| v00002 | R | 13 | MAC address of the web server | `AA:BB:CC:DD:EE:FF` | |
| v00003 | RW | 5 | UI language | `de`,`en`,`fr`,`sl`,`hu`… | `hu` |
| v00004 | RW | 9 | Date | read: per v00052 format; write only `dd.mm.yy` | `2026.12.04` |
| v00005 | RW | 9 | Time | `hh:mm:ss` | `15:49:58` |
| v00006 | RW | 5 | Automatic summer/winter time changeover (not the current season, see below) | 0 off, 1 on | `1` |
| v00051 | RW | 6 | Time zone offset from GMT | -12…14 | `1` |
| v00052 | RW | 5 | Date format | 0 `dd.mm.yy`, 1 `mm.dd.yyyy`, 2 `yyyy.mm.dd` | `2` |
| v00303 | RW | 12 | Serial number | text — **never write** | |
| v00304 | RW | 11 | Production code | text — **never write** | |
| v01101 | R | 7 | Software version | `xx.xx` | `2.26` |

`v00006` is **not** "summer time now": on the recorded fan it reads `1` in December
while `v00005` shows the correct winter (CET) wall-clock time and `v00051 = 1`. The
controller's web interface (system page, firmware 2.26) shows it as the checkbox
"Sommer / Winterzeit", i.e. whether the controller switches between summer and winter
time by itself. A clock sync must write only `v00004` and `v00005` (the local wall-clock
time) and leave `v00006` as the user set it.

### Operation

| Var | Access | count | Meaning | Format / range | Ex. |
|---|---|---|---|---|---|
| v00101 | RW | 5 | Operating mode | 0 = automatic, 1 = manual | `0` |
| v00102 | RW | 5 | Fan stage | 0…4 (0 only if v00020 allows it) | `3` |
| v00103 | R | 6 | Fan control in percent | 0…100 | `60` |
| v00020 | RW | 5 | Minimum fan stage | 0…1 | `0` |
| v00091 | RW | 6 | Party mode duration (min) | 5…180 | `180` |
| v00092 | RW | 5 | Party mode fan stage | 0…4 | `4` |
| v00093 | R | 6 | Party mode remaining (min) | 0…180 | `0` |
| v00094 | RW | 5 | Party mode on/off | 0/1 | `0` |
| v00096 | RW | 6 | Quiet mode duration (min) | 5…180 | `120` |
| v00097 | RW | 5 | Quiet mode fan stage | 0…4 | `0` |
| v00098 | R | 6 | Quiet mode remaining (min) | 0…180 | `0` |
| v00099 | RW | 5 | Quiet mode on/off | 0/1 | `0` |
| v00601 | RW | 5 | Holiday program | 0 off, 1 interval, 2 constant | `0` |
| v00602 | RW | 5 | Holiday fan stage | 1…4 | `1` |
| v00603 | RW | 9 | Holiday start date | date per v00052 | `2016.06.01` |
| v00604 | RW | 9 | Holiday end date | date per v00052 | `2016.06.13` |
| v00605 | RW | 5 | Holiday interval (h) | 1…24 | `2` |
| v00606 | RW | 6 | Holiday on-time per interval (min) | 5…300 | `60` |

### Temperatures and fans (read only)

| Var | count | Meaning | Ex. |
|---|---|---|---|
| v00104 | 8 | Outdoor air temperature (°C, `.1f`) | `0.2` |
| v00105 | 8 | Supply air temperature | `18.4` |
| v00106 | 8 | Exhaust air temperature (leaving the building) | `3.5` |
| v00107 | 8 | Extract air temperature (coming from the rooms) | `22.9` |
| v00108 | 8 | Pre-heater duct sensor T5 | `-` |
| v00110 | 8 | After-heater return sensor T7 (hot water coil) | `-` |
| v00146 | 8 | After-heater duct sensor T6 | `-` |
| v00348 | 6 | Supply fan speed (rpm) | `1491` |
| v00349 | 6 | Extract fan speed (rpm) | `1525` |

Heat recovery efficiency is not a device value; it can be computed as
`(supply − outdoor) / (extract − outdoor)` when `extract − outdoor` is large enough.

### External sensors (read only, 8 slots each)

| Vars | count | Meaning |
|---|---|---|
| v00111…v00118 | 6 | KWL-FTF humidity 1…8 (%) |
| v00119…v00126 | 8 | KWL-FTF temperature 1…8 (°C) |
| v00128…v00135 | 6 | KWL-CO2 1…8 (ppm) |
| v00136…v00143 | 6 | KWL-VOC 1…8 (ppm) |
| v01071…v01078 | 12 | Names of the FTF sensors (URL-encoded) |
| v01081…v01088 | 12 | Names of the CO2 sensors |
| v01091…v01098 | 12 | Names of the VOC sensors |
| v02020…v02027 | 5 | FTF sensor 1…8 installed (0/1) |

On the test device no external sensor is installed: every value reads `-`.

### Demand control settings

| Var | Access | count | Meaning | Range | Ex. |
|---|---|---|---|---|---|
| v00033 | RW | 5 | Humidity control | 0 off, 1 stepped, 2 stepless | `0` |
| v00034 | RW | 5 | Humidity set point (%) | 20…80 | `45` |
| v00035 | RW | 5 | Humidity steps (%) | 5…20 | `10` |
| v00036 | RW | 5 | Humidity stop time (h) | 0…24 | `2` |
| v00037 | RW | 5 | CO2 control | 0 off, 1 stepped, 2 stepless | `0` |
| v00038 | RW | 6 | CO2 set point (ppm) | 300…2000 | `1000` |
| v00039 | RW | 6 | CO2 steps (ppm) | 50…400 | `100` |
| v00040 | RW | 5 | VOC control | 0 off, 1 stepped, 2 stepless | `0` |
| v00041 | RW | 6 | VOC set point (ppm) | 300…2000 | `1200` |
| v00042 | RW | 6 | VOC steps (ppm) | 50…400 | `100` |

The document's text for v00037/v00040 says "0 = off, 2 = stepped, 3 = stepless" but
gives the range 0…2. The controller's own web interface (firmware 2.26) offers exactly
0 = off, 1 = on (stepped), 2 = stepless for all three selects, so 0/1/2 is authoritative.

### Heating, bypass, filter

| Var | Access | count | Meaning | Range | Ex. |
|---|---|---|---|---|---|
| v00024 | RW | 5 | Pre-heater enabled | 0/1 | `1` |
| v00043 | RW | 6 | Comfort temperature (°C) | 10…25 | `17.0` |
| v00201 | RW | 5 | After-heater weekly profile | 0…6 (6 = off) | `5` |
| v01010 | RW | 5 | Pre-heater type | 1…4 | `1` |
| v01035 | RW | 5 | Bypass: room temperature (°C) | 10…40 | `22` |
| v01036 | RW | 5 | Bypass: minimum outdoor temperature (°C) | 5…20 | `17` |
| v01037 | RW | 5 | Bypass: hysteresis (°C, undocumented label) | 3…10 | `4` |
| v01031 | RW | 5 | Filter change flag (0 no, 1 yes) — not the filter notice: it stayed `0` while the web UI showed the filter-change info (see Faults and status) | 0/1 | `0` |
| v01032 | RW | 5 | Filter change interval (months) | 0…12 | `6` |
| v01033 | R | 9 | Filter remaining time (minutes) | | `0` |

### Statistics (read only)

| Var | count | Meaning | Ex. |
|---|---|---|---|
| v01103 | 9 | Supply fan operating time (minutes) | `2507087` |
| v01104 | 9 | Extract fan operating time (minutes) | `2507087` |
| v01105 | 9 | Pre-heater operating time (minutes) | `1438` |
| v01106 | 9 | After-heater operating time (minutes) | `0` |
| v01108 | 9 | Pre-heater output (document: "value/100 in %"; meaning unclear) | `597.76` |
| v01109 | 9 | After-heater output (same) | `0.00` |

### Faults and status

| Var | count | Meaning | Ex. |
|---|---|---|---|
| v01123 | 9 | Errors as integer bit field | `0` |
| v01124 | 6 | Warnings as integer bit field | `0` |
| v01125 | 6 | Infos as integer bit field | `1` |
| v01300 | 5 | Number of active errors | `0` |
| v01301 | 5 | Number of active warnings | `0` |
| v01302 | 5 | Number of active infos | `1` |
| v01303 | 20 | Errors as 32-character `0`/`1` string | `000…0` |
| v01304 | 8 | Warnings as 8-character string | `00000000` |
| v01305 | 8 | Infos as 8-character string | `00000001` |
| v01306 | 20 | Status flags as 32-character string | `00001100000000000000000010000001` |
| v02015 | 5 (W) | Write 1 to clear the last error | |

The meaning of the individual bits is not in the Modbus documentation, but the
controller's own web interface ships it: the status page decodes `v01303`, `v01304` and
`v01305` with the text table `data/err_<lang>.xml` served by the controller (read from
firmware 2.26 on 2026-12-06). The web interface reverses the string and numbers the set
bits from 1, so the **rightmost character is bit 0** (web UI number 1), matching the
integer fields (`v01125 = 1` ↔ `v01305 = 00000001`). The meanings below are paraphrased
from that table; `—` marks an unused bit. On the recorded fan `v01305 = 00000001` and the
web UI showed "Infos: 1 – Filter change" while `v01033 = 0` and `v01031 = 0`: the filter
notice follows the remaining filter time, not `v01031`.

**Errors (v01303, 32 bits)**

| Bit (`active_bits`) | Web UI no. | Meaning |
|---|---|---|
| 0 | 1 | Supply air fan speed error (outdoor air side) |
| 1 | 2 | Extract air fan speed error |
| 2 | 3 | — |
| 3 | 4 | SD card error while writing the EEPROM data (flash ring buffer full) |
| 4 | 5 | Bus over-current |
| 5 | 6 | — |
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

**Warnings (v01304, 8 bits)**

| Bit (`active_bits`) | Web UI no. | Meaning |
|---|---|---|
| 0 | 1 | Internal humidity sensor missing or not sending data |
| 1 | 2 | — |
| 2 | 3 | — |
| 3 | 4 | — |
| 4 | 5 | — |
| 5 | 6 | — |
| 6 | 7 | — |
| 7 | 8 | — |

**Infos (v01305, 8 bits)**

| Bit (`active_bits`) | Web UI no. | Meaning |
|---|---|---|
| 0 | 1 | Filter change |
| 1 | 2 | Frost protection of the heat exchanger |
| 2 | 3 | — |
| 3 | 4 | Bus component lost |
| 4 | 5 | — |
| 5 | 6 | — |
| 6 | 7 | — |
| 7 | 8 | — |

`v01306` (status flags) is used by the web interface only to switch page panels
(commissioning not done, external contact, party/quiet state and so on); its bits are not
listed there in a readable form and are not exposed by the integration.

### Never write from the integration

v00000, v00001, v00003, v00012…v00019 (fan voltages), v00021…v00023, v00025…v00032,
v00053, v00303, v00304, v01017…v01021, v01041 (reset time programs), **v01042 (factory
reset)**, v01050/v01051, v01061…v01068, v02013.
