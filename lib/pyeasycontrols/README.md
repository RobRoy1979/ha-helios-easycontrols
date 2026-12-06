# pyeasycontrols

Async Python library for Helios KWL ventilation units with easyControls 2.x
controllers. It speaks the controller's text-variable protocol over
Modbus-TCP (FC03 read, FC16 write) and is used by the
[Helios easyControls](https://github.com/robroy1979/ha-helios-easycontrols)
Home Assistant integration.

- Serialised requests over a single TCP connection, per-request timeout and
  automatic reconnect.
- A variable catalogue (name, type, range, writability) checked before every
  read and write; writes are verified by reading the value back.
- Typed models (`DeviceInfo`, `Snapshot`) and high-level operations (fan
  stage, operating mode, party/quiet timers, holiday program, clock sync).
- `pyeasycontrols.testing.FakeEasyControls`: an asyncio Modbus-TCP simulator
  of the controller for tests and development.

## Usage

```python
from pyeasycontrols import EasyControlsClient

async with EasyControlsClient("192.0.2.10") as client:
    info = await client.get_device_info()
    values = await client.read_many(["v00101", "v00102", "v00104"])
    await client.set_fan_stage(2)
```

Requires Python 3.14 or newer. The library is licensed under the Business
Source License 1.1 (see `LICENSE` in this directory and the repository root).