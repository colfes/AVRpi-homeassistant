# Pioneer AVR (AVRpi) for Home Assistant

Control Pioneer VSX / SC network receivers (the generation of about 2009–2016, such as the **VSX-921**) from Home Assistant: power, volume, mute, input and listening mode, with live updates and a **hard volume ceiling** that Home Assistant can never exceed.

![Setup dialog](docs/screenshots/setup.png)

## Features

- **Media player** for the main zone: on/off, volume slider, volume up/down, mute, input selection (with the names set on the receiver), listening mode.
- **Volume (dB)** number entity, convenient for automations ("set to −35 dB").
- **Volume ceiling** (default −10 dB, changeable in the options at any time, applied immediately):
  - 100 % on the volume slider equals the ceiling.
  - Volume up stops at the ceiling; Home Assistant never sends anything louder (details below).
- **Live updates**: changes made with the remote, the front panel or another app show up immediately (the receiver pushes them; no polling).
- **Hide unused inputs** from the input list (options).
- **Clear errors**: commands sent while the receiver is in standby are refused with "The receiver is in standby" instead of a cryptic receiver error.
- **Automatic port detection** (23, then 8102), discovery via SSDP, and an option to change the address later (*Reconfigure*).
- English and German translations, diagnostics download for bug reports.

| Device page | Listening modes | Volume in dB |
|---|---|---|
| ![Device](docs/screenshots/device.png) | ![Listening modes](docs/screenshots/listening_modes.png) | ![Volume dB](docs/screenshots/volume_db.png) |

## Supported receivers

Pioneer receivers that speak the Pioneer ASCII control protocol over the network (telnet port 23 or 8102). This is typically the 2009–2016 range (VSX-921, VSX-1021, VSX-922, VSX-930, SC-LX…).

- **Pioneer receivers from 2016 on** use the Onkyo protocol. Use Home Assistant's [Onkyo integration](https://www.home-assistant.io/integrations/onkyo/) for those.
- **Tested** against a simulated VSX-921 (see [CONTRIBUTING.md](CONTRIBUTING.md)). The protocol handling comes from [aiopioneer](https://github.com/crowbarz/aiopioneer), which the community has used on many models. Please report your model's behaviour (see [Troubleshooting](#troubleshooting)).

## Installation

### Home Assistant Marketplace (2026.11 and later) or HACS

The Marketplace is the successor of HACS and uses the same repositories.

1. Open **Settings → Marketplace** (or HACS on older versions).
2. Add a custom repository: `https://github.com/colfes/AVRpi-homeassistant`, category *Integration*.
3. Install **Pioneer AVR (AVRpi)** and restart Home Assistant.

### Manual

Copy `custom_components/pioneer_avr` into your Home Assistant `config/custom_components/` folder and restart.

## Setup

1. **Prepare the receiver**
   - Give it a fixed IP address in your router.
   - Enable **Network Standby** in its network setup menu (see the receiver's manual). Without it, the receiver drops off the network in standby and cannot be switched on remotely.
2. **Add the integration**: *Settings → Devices & services → Add integration → Pioneer AVR (AVRpi)*.
   - Enter the IP address.
   - Leave **Port** empty to detect it.
   - Choose the **volume ceiling**.
   - If the receiver was discovered automatically, just confirm it.

**Options** (*⋮ → Configure* on the integration): the volume ceiling and the inputs to hide. Changes apply immediately, without reconnecting.

![Options](docs/screenshots/options.png)

> **Port 8102 accepts only one connection.** If a phone app (AVRpi, iControlAV) uses port 8102, Home Assistant must use port 23, or the other way round. Port 23 accepts several clients.

## The volume ceiling

Home Assistant will never ask the receiver for a volume above the ceiling. This holds for the slider, volume up, the dB entity, automations and scripts:

- **The slider is scaled to the ceiling.** 100 % equals the ceiling, so `media_player.volume_set` with `1.0` sets exactly the ceiling.
- **Volume up is an exact step.** It sets the current volume + 1 dB, capped at the ceiling. The receiver's own "volume up" command, which could overshoot, is never used.
- **Higher values are refused.** Asking for more, for example `number.set_value` with −5 dB when the ceiling is −10 dB, fails with an error message.
- **Two independent checks.** The ceiling is checked in this integration before anything is sent, and again by the aiopioneer library, which is configured with the same maximum.
- **Models without absolute volume** (e.g. VSX-S510, VSX-528) can only step up and down, and a step can be larger than the gap to the target. On those, raising stops one 0.5 dB step below the ceiling, so the last step can never end above it.
- **Changing the ceiling changes what a slider percentage means**. For automations, prefer the dB entity: −35 dB stays −35 dB.
- **The receiver itself is not limited.** If someone turns it up with the remote or the knob, Home Assistant shows the real value (slider at 100 %, dB entity above its maximum). *Volume down* then brings it straight back to the ceiling.

**Second layer on the receiver itself (recommended):** Pioneer receivers have their own limit, under *System Setup → Other Setup → Volume Setup → Volume Limit* (Off / −20 dB / −10 dB / 0 dB on the VSX-921). It also applies to the remote and the front panel. There is no known network command for it, so set it once on the receiver.

The volume scale: the receiver counts 0.5 dB steps from 0 (minimum, "---") to 185 (+12 dB); 161 is 0 dB.

## Entities

| Entity | Description |
|---|---|
| `media_player.pioneer_vsx_921` | Main zone: power, volume (0–100 % of the ceiling), mute, input, listening mode. |
| `number.pioneer_vsx_921_volume` | Volume in dB (−80 dB … ceiling, 0.5 dB steps). Shows the last known volume in standby; changing it then is refused. |

The listening mode list is deliberately short: *Auto Surround*, *Auto Level Control*, *Auto Surround / Stream Direct*, *Direct*, *Pure Direct*, *Stereo*, *Standard* (stereo sources only) and *Extended Stereo*. Use these exact names in automations. Modes that don't fit the current signal are hidden. Other modes selected on the receiver are still shown, with the receiver's own name (e.g. `ACTION`).

Volume, mute, input and listening-mode commands need the receiver switched on; in standby they fail with a clear message, so an automation should call `media_player.turn_on` first.

### Automation examples

```yaml
# Movie night: switch on, select the Blu-ray player, set a comfortable level
actions:
  - action: media_player.turn_on
    target: { entity_id: media_player.pioneer_vsx_921 }
  - action: media_player.select_source
    target: { entity_id: media_player.pioneer_vsx_921 }
    data: { source: BD }
  - action: number.set_value
    target: { entity_id: number.pioneer_vsx_921_volume }
    data: { value: -35 }
```

```yaml
# Quiet hours: if it gets louder than -30 dB after 22:00, turn it down
triggers:
  - trigger: numeric_state
    entity_id: number.pioneer_vsx_921_volume
    above: -30
conditions:
  - condition: time
    after: "22:00:00"
actions:
  - action: number.set_value
    target: { entity_id: number.pioneer_vsx_921_volume }
    data: { value: -30 }
```

## Troubleshooting

- **Cannot connect**
  - Check the address.
  - Check that no other app holds port 8102 (try port 23).
  - Unplug the receiver for a minute if its network interface hangs.
- **Cannot switch on**: enable *Network Standby* on the receiver.
- **Debug logs**: *Settings → Devices & services → Pioneer AVR (AVRpi) → ⋮ → Enable debug logging*.
- **Diagnostics**: *⋮ → Download diagnostics*. The model, firmware and what the receiver reported, with address and MAC removed. Attach it to an [issue](https://github.com/colfes/AVRpi-homeassistant/issues).

## Roadmap

Planned next: zone 2, tone (bass/treble), speaker A/B, the full listening-mode list as an option, tuner presets, play/pause for network/Bluetooth sources, dialog enhancement and other sound settings. Most of this is already supported by aiopioneer, so each needs only a few entities.

## Credits and how this compares

- **[AVRpi](https://github.com/domblb/avrpi)** (Android/web app). This project started from it.
  - Its protocol notes and VSX-921 observations guided the design.
  - The simulated receiver used for testing follows its `fake-device.js`.
  - The idea of a volume ceiling also comes from it.
- **[aiopioneer](https://github.com/crowbarz/aiopioneer)** (Apache-2.0) does all the protocol work: connection, reconnects, command pacing, retries, decoding, per-model quirks.
- **[ha-pioneer_async](https://github.com/crowbarz/ha-pioneer_async)** is the full-featured Home Assistant integration built on aiopioneer, with all zones, tuner, DSP and video settings and about 40 entities. If you want everything now, use that one. This integration differs on purpose:
  - **A hard volume ceiling** as described above. There, volume up uses the receiver's relative command and can pass any limit.
  - **A dB number entity** for automations.
  - **A deliberately small surface.** Only the "basic" function group is queried, which keeps the connection quiet and avoids decoding errors seen on VSX-1021-type models (aiopioneer issue #95).
  - **Automatic port detection** and a short listening-mode list.
  - **An automated test suite** against a simulated receiver.
- Home Assistant's built-in [Pioneer integration](https://www.home-assistant.io/integrations/pioneer/) is configured in YAML only and opens a new connection for each command. Users report that this destabilises the receivers.

Pioneer is a trademark of its owner. This project is not affiliated with Pioneer or Onkyo.

## License

MIT, see [LICENSE](LICENSE). Dependencies keep their own licenses (aiopioneer: Apache-2.0).
