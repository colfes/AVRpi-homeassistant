# Pioneer AVR (AVRpi) for Home Assistant

Control Pioneer VSX / SC network receivers (the generation of about 2009–2016, such as the **VSX-921**) from Home Assistant: power, volume, mute, input, listening mode, MCACC memories, radio presets, "now playing", zone 2 and more, with live updates and a **hard volume ceiling** that Home Assistant can never exceed.

![Setup dialog](docs/screenshots/setup.png)

## Features

- **Media player** for the main zone: on/off, volume slider, volume up/down, mute, input selection (with the names set on the receiver), listening mode.
- **Volume up / Volume down buttons**: easier to hit on a phone than the slider. They sit next to the volume on the device page; on a dashboard, the tile card's *volume buttons* do the same (see the [example](#hearing-modes-example-dashboard-and-scripts)). The step per press is an option (default 1 dB).
- **Now playing**: on network inputs (internet radio, media server, AirPlay, Spotify Connect), USB and Bluetooth, the media player shows the station or track from the receiver's display, with play/pause/stop/next/previous. On the tuner, next/previous step through the presets. A **Display** sensor shows the front-panel text on every input. Text that scrolls on the receiver's display is shown in full.
- **Volume (dB)** number entity, convenient for automations ("set to −35 dB").
- **Volume ceiling** (default −10 dB, changeable in the options at any time, applied immediately):
  - 100 % on the volume slider equals the ceiling.
  - Volume up stops at the ceiling; Home Assistant never sends anything louder (details below).
- **Selects** for dashboards and automations:
  - input and listening mode;
  - **MCACC memory**, with names you choose ("Movie", "Night"). Together with the listening mode and dynamic range compression, this gives you switchable "hearing modes" (see the [example](#hearing-modes-example-dashboard-and-scripts));
  - **dynamic range compression** (off, auto, medium, maximum), the classic night mode;
  - **dialog enhancement** (off, flat, +1 … +4): clearer speech, also good at night;
  - **sleep timer** (30/60/90 minutes);
  - **radio preset**, with names you choose. Selecting one switches to the tuner input first.
- **Listening modes to offer**: a short list by default; pick more from the receiver's full list (Action, Drama, Advanced Game, Dolby Pro Logic II …) in the options.
- **Zone 2** (optional, off by default): a sub-device "Zone 2" with its own media player, volume buttons, volume in dB and its own ceiling. Switch it on in the options if you have speakers on the zone 2 outputs; single-zone setups never see it.
- **Rarely used, disabled by default**: speakers A/B (only for a second pair of speakers), display brightness and tone control (bass/treble on or bypassed). Enable them on the device page if you want them.
- **Live updates**: changes made with the remote, the front panel or another app show up immediately (the receiver pushes them; no polling).
- **Hide unused inputs** from the input lists (options).
- **Settings your model lacks** (the receiver answers "unknown command") show as *unavailable* instead of failing silently.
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

Setup asks only for the address and the ceiling; everything else has a sensible default. **Options** (*Configure* on the integration) is a small menu. Changes apply immediately, without reconnecting.
- **Volume ceiling, volume step and inputs**: the ceiling, how much one *Volume up/down* press changes (0.5–5 dB, default 1 dB), and which inputs to hide.
- **Listening modes to offer**: which modes appear in the lists. Defaults: the short list below.
- **Names of the MCACC memories**: name the memories you use (e.g. M1 "Movie", M2 "Night"). Memories without a name are not offered. Defaults: M1 … M6.
- **Names of the radio presets**: one preset per line, as stored on the receiver, e.g. `A1 = Radio 1`. Only these presets are offered. Empty: all 63 presets (A1 … G9) by number.
- **Zone 2** (only shown if the receiver has one): control zone 2, and its own volume ceiling. Switching it on or off reconnects once.

Automations select MCACC memories and presets by these names. Renaming one means updating automations that use it.

| Options menu | MCACC names |
|---|---|
| ![Options](docs/screenshots/options.png) | ![MCACC names](docs/screenshots/options_mcacc.png) |

> **Port 8102 accepts only one connection.** If a phone app (AVRpi, iControlAV) uses port 8102, Home Assistant must use port 23, or the other way round. Port 23 accepts several clients.

## The volume ceiling

Home Assistant will never ask the receiver for a volume above the ceiling. This holds for the slider, volume up, the dB entity, automations and scripts:

- **The slider is scaled to the ceiling.** 100 % equals the ceiling, so `media_player.volume_set` with `1.0` sets exactly the ceiling.
- **Volume up is an exact step.** It sets the current volume + one step (1 dB unless changed in the options), capped at the ceiling. This holds for the media player, the *Volume up* button and the dashboard's volume buttons. The receiver's own "volume up" command, which could overshoot, is never used.
- **Higher values are refused.** Asking for more, for example `number.set_value` with −5 dB when the ceiling is −10 dB, fails with an error message.
- **Two independent checks.** The ceiling is checked in this integration before anything is sent, and again by the aiopioneer library, which is configured with the same maximum.
- **Models without absolute volume** (e.g. VSX-S510, VSX-528) can only step up and down, and a step can be larger than the gap to the target. On those, raising stops one 0.5 dB step below the ceiling, so the last step can never end above it.
- **Changing the ceiling changes what a slider percentage means**. For automations, prefer the dB entity: −35 dB stays −35 dB.
- **The receiver itself is not limited.** If someone turns it up with the remote or the knob, Home Assistant shows the real value (slider at 100 %, dB entity above its maximum). *Volume down* then brings it straight back to the ceiling.

**Second layer on the receiver itself (recommended):** Pioneer receivers have their own limit, under *System Setup → Other Setup → Volume Setup → Volume Limit* (Off / −20 dB / −10 dB / 0 dB on the VSX-921). It also applies to the remote and the front panel. There is no known network command for it, so set it once on the receiver.

The volume scale: the receiver counts 0.5 dB steps from 0 (minimum, "---") to 185 (+12 dB); 161 is 0 dB.

**Zone 2** has a scale of its own (1 dB steps, −80 … 0 dB) and its own ceiling (default −10 dB, in the *Zone 2* options). The same rules apply there.

## Entities

| Entity | Description |
|---|---|
| `media_player.pioneer_vsx_921` | Main zone: power, volume (0–100 % of the ceiling), mute, input, listening mode. On network, USB and Bluetooth inputs and the tuner also media controls and the station/track as title (state *playing*/*paused*). |
| `button.pioneer_vsx_921_volume_up` / `_volume_down` | One volume step up or down (never past the ceiling). |
| `number.pioneer_vsx_921_volume` | Volume in dB (−80 dB … ceiling, 0.5 dB steps). Shows the last known volume in standby; changing it then is refused. |
| `sensor.pioneer_vsx_921_display` | The front-panel text (input, station, track). *Unknown* in standby. |
| `select.pioneer_vsx_921_input` | Input (same list as the media player). |
| `select.pioneer_vsx_921_listening_mode` | Listening mode (same list as the media player). |
| `select.pioneer_vsx_921_mcacc_memory` | MCACC memory, by the names from the options. *Unknown* if a memory without a name is active. |
| `select.pioneer_vsx_921_dynamic_range_compression` | `off`, `auto`, `mid`, `max`. |
| `select.pioneer_vsx_921_dialog_enhancement` | `off`, `flat`, `up_1` … `up_4`. |
| `select.pioneer_vsx_921_sleep_timer` | `off`, `30_min`, `60_min`, `90_min`. While a timer runs, it shows the setting it counts down from. |
| `select.pioneer_vsx_921_radio_preset` | Radio preset, by the names from the options. *Unknown* when not listening to the tuner. |
| `select.pioneer_vsx_921_speakers` | *Disabled by default.* `off`, `a`, `b`, `a_b`. Only useful with a second pair of speakers on the *Speaker B* terminals (set *Speaker System* to *Speaker B* on the receiver). `off` silences all speakers (headphones only). |
| `select.pioneer_vsx_921_display_brightness` | *Disabled by default.* `brightest`, `bright`, `dark`, `off`. The protocol cannot read it back, so it shows the last value set from Home Assistant. |
| `switch.pioneer_vsx_921_tone_control` | *Disabled by default.* On: bass and treble as set on the receiver. Off: tone bypass. |
| `media_player.pioneer_vsx_921_zone_2`, `button.…_zone_2_volume_up`/`_down`, `number.…_zone_2_volume` | *Only with zone 2 switched on in the options.* Power, volume (with its own ceiling), mute and input of zone 2. |

In automations, select options are the values in the right column (e.g. `max`, `a_b`); the UI shows them translated ("Maximum", "A+B"). The entity IDs above are the English ones; Home Assistant derives them from your language when the integration is added.

The listening mode list is short by default: *Auto Surround*, *Auto Level Control*, *Auto Surround / Stream Direct*, *Direct*, *Pure Direct*, *Stereo*, *Standard* (stereo sources only) and *Extended Stereo*. Add more in the options (*Listening modes to offer*); not every receiver has every mode. Use the names exactly as shown in automations. Modes that don't fit the current signal (stereo or multichannel) are hidden. A mode selected on the receiver that is not offered is still shown by name (e.g. *Action*).

![Listening modes to offer](docs/screenshots/options_listening_modes.png)

All commands except power need the receiver switched on; in standby they fail with a clear message, so an automation should call `media_player.turn_on` first. In standby, the selects show *unknown*.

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

### Hearing modes: example dashboard and scripts

MCACC memories store the speaker calibration and equalizer (including the subwoofer level). Set up a few on the receiver (e.g. M1 with the normal calibration, M2 with less bass and a lower subwoofer level), name them in the options, and combine them with other settings in scripts:

```yaml
# scripts.yaml
movie_night:
  alias: Movie night
  icon: mdi:movie-open
  sequence:
    - action: media_player.turn_on
      target: { entity_id: media_player.pioneer_vsx_921 }
    - delay: { seconds: 5 } # the receiver needs a moment after switching on
    - action: media_player.select_source
      target: { entity_id: media_player.pioneer_vsx_921 }
      data: { source: BD }
    - action: select.select_option
      target: { entity_id: select.pioneer_vsx_921_mcacc_memory }
      data: { option: Movie }
    - action: select.select_option
      target: { entity_id: select.pioneer_vsx_921_dynamic_range_compression }
      data: { option: "off" }
    - action: select.select_option
      target: { entity_id: select.pioneer_vsx_921_dialog_enhancement }
      data: { option: "off" }
    - action: number.set_value
      target: { entity_id: number.pioneer_vsx_921_volume }
      data: { value: -30 }

night_mode:
  alias: Night mode
  icon: mdi:weather-night
  sequence:
    - action: select.select_option
      target: { entity_id: select.pioneer_vsx_921_mcacc_memory }
      data: { option: Night }
    - action: select.select_option
      target: { entity_id: select.pioneer_vsx_921_dynamic_range_compression }
      data: { option: max }
    - action: select.select_option # clearer speech at low volume
      target: { entity_id: select.pioneer_vsx_921_dialog_enhancement }
      data: { option: up_2 }
    - action: number.set_value
      target: { entity_id: number.pioneer_vsx_921_volume }
      data: { value: -45 }
```

A dashboard for it (*Settings → Dashboards → Add dashboard*, then *⋮ → Raw configuration editor*). The first card has large **− / +** volume buttons, which work better on a phone than a slider:

```yaml
views:
  - title: Living room
    cards:
      - type: tile
        entity: media_player.pioneer_vsx_921
        features_position: bottom
        features:
          - type: media-player-volume-buttons # − / + : one volume step per press
          - type: media-player-playback # play/pause, next (network, USB, tuner)
          - type: media-player-source
      - type: tile
        entity: sensor.pioneer_vsx_921_display # now playing
      - type: tile
        entity: select.pioneer_vsx_921_mcacc_memory
        features: [{ type: select-options }]
      - type: entities
        entities:
          - select.pioneer_vsx_921_listening_mode
          - select.pioneer_vsx_921_dynamic_range_compression
          - select.pioneer_vsx_921_dialog_enhancement
          - select.pioneer_vsx_921_sleep_timer
          - select.pioneer_vsx_921_radio_preset
      - type: horizontal-stack
        cards:
          - type: button
            entity: script.movie_night
            tap_action: { action: toggle }
          - type: button
            entity: script.night_mode
            tap_action: { action: toggle }
```

This is how it looks in German, right after pressing *Nachtmodus* (night mode), on a computer and on a phone:

| Computer | Phone |
|---|---|
| ![Example dashboard](docs/screenshots/dashboard_de.png) | ![Example dashboard on a phone](docs/screenshots/dashboard_mobile_de.png) |

The *Volume up/down* buttons can also go anywhere else, e.g. as buttons on another dashboard or in the phone app's widgets: `button.pioneer_vsx_921_volume_up` and `button.pioneer_vsx_921_volume_down`.

### Now playing and media controls

On network inputs (internet radio, media server, favourites, AirPlay, Spotify Connect), USB/iPod and the Bluetooth adapter, the media player offers play, pause, stop, next and previous, and shows what the receiver's display shows (station, track) as its title. On the tuner, *next*/*previous* step through the presets.

- The receiver does not report whether it is paused. The media player shows *paused* after a pause or stop from Home Assistant and *playing* otherwise (also after choosing such an input).
- The receiver's display has 14 characters. Longer text scrolls there; the integration puts it back together and shows it in full once it has scrolled through once. Until then, the first part is shown.
- Volume and mute messages that flash up on the display are ignored; they have entities of their own.

![Now playing](docs/screenshots/now_playing.png)

### Music Assistant (Spotify Connect, AirPlay)

[Music Assistant](https://www.music-assistant.io/) streams Spotify, internet radio and your music library to the receiver over AirPlay. To make it switch the receiver on and respect the volume ceiling:

1. In Music Assistant, add the **Home Assistant** plugin (*Settings → Plugins*) with your Home Assistant URL and a long-lived access token.
2. In the receiver's player settings in Music Assistant, set **Power control** and **Volume control** to `media_player.pioneer_vsx_921`. Music Assistant then switches the receiver on before playing, and its volume goes through this integration: 100 % in Music Assistant equals the ceiling.

AirPlay can otherwise set the receiver's volume directly, past the ceiling. Also set the receiver's own *Volume Limit* (see [the volume ceiling](#the-volume-ceiling)).

To switch the receiver off after Music Assistant has stopped playing for a while (Music Assistant knows when playback really stops; the receiver does not report it):

```yaml
# automations.yaml
- alias: Receiver off after 20 minutes without music
  triggers:
    - trigger: state
      entity_id: media_player.vsx_921 # Music Assistant's player for the receiver: check its entity ID
      to: idle
      for: { minutes: 20 }
  conditions: # only if nobody switched to the TV or another input meanwhile
    - condition: state
      entity_id: media_player.pioneer_vsx_921
      attribute: source
      state: NETWORK # the input AirPlay plays on; see the receiver's input list
  actions:
    - action: media_player.turn_off
      target: { entity_id: media_player.pioneer_vsx_921 }
```

### Switching the TV on or off

The receiver's control protocol has no command for the TV. Ways to do it:

- **HDMI control (CEC)**: enable *HDMI Setup → Control* on the receiver and CEC on the TV (Anynet+, Simplink, Bravia Sync …). The TV then usually follows the receiver: it switches on when the receiver selects an HDMI input and off when the receiver goes to standby.
- **The TV's own integration** in Home Assistant (LG webOS, Samsung, Philips, Sony Bravia, Android TV, …) switches only the TV.
- **An infrared blaster** (e.g. Broadlink) for TVs without network control.

## Troubleshooting

- **Cannot connect**
  - Check the address.
  - Check that no other app holds port 8102 (try port 23).
  - Unplug the receiver for a minute if its network interface hangs.
- **Cannot switch on**: enable *Network Standby* on the receiver.
- **Debug logs**: *Settings → Devices & services → Pioneer AVR (AVRpi) → ⋮ → Enable debug logging*.
- **Diagnostics**: *⋮ → Download diagnostics*. The model, firmware and what the receiver reported (including the last display frames), with address and MAC removed. Attach it to an [issue](https://github.com/colfes/AVRpi-homeassistant/issues).
- **The display sensor shows parts of a text, or changes often**: please send diagnostics while that happens; the last 30 display frames in it show how your model scrolls.

## Roadmap

Possible next steps: checks against more real receivers (please send diagnostics), zone 3 and HDZone, channel levels, and track details (artist, album) from the network screens on models that report them.

## Credits and how this compares

- **[AVRpi](https://github.com/domblb/avrpi)** (Android/web app). This project started from it.
  - Its protocol notes and VSX-921 observations guided the design.
  - The simulated receiver used for testing follows its `fake-device.js`.
  - The idea of a volume ceiling also comes from it.
- **[aiopioneer](https://github.com/crowbarz/aiopioneer)** (Apache-2.0) does all the protocol work: connection, reconnects, command pacing, retries, decoding, per-model quirks.
- **[ha-pioneer_async](https://github.com/crowbarz/ha-pioneer_async)** is the full-featured Home Assistant integration built on aiopioneer, with all zones, tuner, DSP and video settings and about 40 entities. If you want everything now, use that one. This integration differs on purpose:
  - **A hard volume ceiling** as described above. There, volume up uses the receiver's relative command and can pass any limit.
  - **A dB number entity** for automations.
  - **A deliberately small surface.** Only the "basic" function group plus a handful of chosen settings are queried, which keeps the connection quiet and avoids decoding errors seen on VSX-1021-type models (aiopioneer issue #95).
  - **Names for MCACC memories and radio presets**, so automations read `option: Night` instead of a number.
  - **Automatic port detection**, a short listening-mode list you can extend, and zone 2 only when you ask for it.
  - **The full now-playing text**, reassembled from the scrolling display, instead of the 14 characters shown at the moment.
  - **An automated test suite** against a simulated receiver.
- Home Assistant's built-in [Pioneer integration](https://www.home-assistant.io/integrations/pioneer/) is configured in YAML only and opens a new connection for each command. Users report that this destabilises the receivers.

Pioneer is a trademark of its owner. This project is not affiliated with Pioneer or Onkyo.

## License

MIT, see [LICENSE](LICENSE). Dependencies keep their own licenses (aiopioneer: Apache-2.0).
