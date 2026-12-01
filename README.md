# Pioneer AVR (AVRpi) for Home Assistant

Control your Pioneer AV receiver from Home Assistant: switch it on and off, change the volume, the input and the sound, see what is playing, and navigate its menus from your phone. Made for the Pioneer VSX/SC network receivers of about 2009–2016, such as the **VSX-921**.

A **volume ceiling** protects your ears, speakers and neighbours: Home Assistant never sets the receiver louder than the limit you choose, not by a slider, a button or an automation.

| On a phone | The remote page |
|---|---|
| ![Example dashboard on a phone](docs/screenshots/dashboard_mobile_de.png) | ![Remote page](docs/screenshots/remote_pad_de.png) |

*(Screenshots from a German Home Assistant; the integration speaks English and German.)*

## What you can do

- **The basics**: on/off, volume, mute, input (with the names you set on the receiver).
- **Large volume buttons** for phones, plus volume in dB for automations ("set to −35 dB").
- **Sound settings**: listening mode, MCACC memory, dynamic range compression, dialog enhancement, sleep timer. New to these terms? See [the receiver's features explained](#the-receivers-features-explained).
- **"Hearing modes"**: one tap switches several settings at once, e.g. *Movie night* or *Night mode* ([example](#hearing-modes-movie-night-and-night-mode)).
- **Now playing**: station or track on internet radio, AirPlay, Spotify Connect, USB and Bluetooth, with play/pause and next. Radio presets with your own names.
- **The receiver's menus from your phone**: arrow keys, OK, back, home menu and the audio, video, HDMI and speaker-level menus, on a page of their own that stays out of the way ([remote control](#remote-control-and-setup-menus)).
- **Zone 2** for speakers in a second room, only if you want it.
- **Live updates**: changes made with the remote or on the receiver show up at once.

## Supported receivers

Pioneer receivers that can be controlled over the network with Pioneer's own command set (port 23 or 8102). This is typically the 2009–2016 range: VSX-921, VSX-1021, VSX-922, VSX-930, SC-LX and similar.

- **Pioneer receivers from 2016 on** use the Onkyo protocol. Use Home Assistant's [Onkyo integration](https://www.home-assistant.io/integrations/onkyo/) for those.
- **Tested** against a simulated VSX-921 (see [CONTRIBUTING.md](CONTRIBUTING.md)). The protocol handling comes from [aiopioneer](https://github.com/crowbarz/aiopioneer), which the community has used on many models. Not every model has every setting; settings your model lacks show as *unavailable*. Please report how your model behaves (see [Troubleshooting](#troubleshooting)).

## Installation

**Home Assistant Marketplace (2026.11 and later) or HACS.** The Marketplace is the successor of HACS and uses the same repositories.

1. Open **Settings → Marketplace** (or HACS on older versions).
2. Add a custom repository: `https://github.com/colfes/AVRpi-homeassistant`, category *Integration*.
3. Install **Pioneer AVR (AVRpi)** and restart Home Assistant.

**Manual:** copy `custom_components/pioneer_avr` into your Home Assistant `config/custom_components/` folder and restart.

## Setup

1. **Prepare the receiver**
   - Give it a fixed IP address in your router, so Home Assistant always finds it.
   - Switch on **Network Standby** in the receiver's network setup menu (see its manual). Without it, the receiver goes offline in standby and cannot be switched on from Home Assistant. It costs a little standby power.
2. **Add the integration**: *Settings → Devices & services → Add integration → Pioneer AVR (AVRpi)*.
   - Enter the IP address. Leave **Port** empty; it is detected.
   - Choose the **volume ceiling**: the loudest volume Home Assistant may ever set. −10 dB is loud in most living rooms; you can change it later.
   - If Home Assistant found the receiver by itself, just confirm it.

   ![Setup dialog](docs/screenshots/setup.png)

That's all. Everything else has a sensible default and can be changed later under **Configure** on the integration:

| Option | What it does |
|---|---|
| Volume ceiling, volume step and inputs | The ceiling; how much one press on *Volume up/down* changes (0.5–5 dB, default 1 dB); inputs to hide from the lists (e.g. inputs nothing is connected to). |
| Listening modes to offer | Which listening modes appear in the lists. Default: a short list of the common ones. |
| Names of the MCACC memories | Names such as "Movie" or "Night" for the memories you use. Memories without a name are not offered. |
| Names of the radio presets | One per line, as stored on the receiver, e.g. `A1 = Radio 1`. Only these are offered; empty: all 63 by number. |
| Zone 2 | Only shown if your receiver has a zone 2. Switches zone 2 on, with its own ceiling. |

Changes apply immediately. Automations select MCACC memories and presets by their names, so renaming one means updating the automations that use it.

| Options menu | MCACC names |
|---|---|
| ![Options](docs/screenshots/options.png) | ![MCACC names](docs/screenshots/options_mcacc.png) |

> **Port 8102 accepts only one connection.** If a phone app (AVRpi, iControlAV) uses port 8102, Home Assistant must use port 23, or the other way round. Port 23 accepts several connections.

## Using it

### On the device page

*Settings → Devices & services → Pioneer AVR (AVRpi) → Pioneer VSX-921* shows everything: power, volume (with *Volume up* and *Volume down* right next to it), input, the sound settings and the display text. Rarely needed settings start hidden (*+N disabled entities* at the bottom): speakers A/B, display brightness and tone control.

### An example dashboard

A dashboard made for a phone has two pages:

- **The main page**: a card with large **− / +** volume buttons, play/pause/next and the input; the receiver's display text; the MCACC memory; the sound settings; and buttons for *Movie night*, *Night mode* and *Remote*.
- **The remote page**: arrow keys, OK, back, the receiver's menus. It is a *sub-page*: it doesn't appear in the dashboard's tab bar, only the *Remote* button opens it, and the arrow at the top leads back.

To use it: create the scripts from [the next section](#hearing-modes-movie-night-and-night-mode), then *Settings → Dashboards → Add dashboard*, open it, *⋮ → Edit dashboard → ⋮ → Raw configuration editor*, and paste the YAML below. In the *Remote* button, replace `dashboard-receiver` with your dashboard's address (shown in the browser's address bar, e.g. `/dashboard-receiver/0`).

<details>
<summary>Dashboard YAML (both pages)</summary>

```yaml
views:
- title: Living room
  cards:
  - type: tile
    entity: media_player.pioneer_vsx_921
    features_position: bottom
    features:
    - {type: media-player-volume-buttons}
    - {type: media-player-playback}
    - {type: media-player-source}
  - {type: tile, entity: sensor.pioneer_vsx_921_display}
  - type: tile
    entity: select.pioneer_vsx_921_mcacc_memory
    features:
    - {type: select-options}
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
      name: Movie night
      tap_action: {action: toggle}
    - type: button
      entity: script.night_mode
      name: Night mode
      tap_action: {action: toggle}
    - type: button
      icon: mdi:remote-tv
      name: Remote
      tap_action: {action: navigate, navigation_path: /dashboard-receiver/remote}
- title: Remote
  path: remote
  subview: true
  cards:
  - {type: tile, entity: sensor.pioneer_vsx_921_display, name: Display}
  - type: grid
    columns: 3
    square: false
    cards:
    - type: button
      icon: mdi:home
      icon_height: 48px
      tap_action:
        action: perform-action
        perform_action: remote.send_command
        target: {entity_id: remote.pioneer_vsx_921_remote}
        data: {command: home_menu}
      show_name: true
      name: Menu
    - type: button
      icon: mdi:arrow-up-bold
      icon_height: 48px
      tap_action:
        action: perform-action
        perform_action: remote.send_command
        target: {entity_id: remote.pioneer_vsx_921_remote}
        data: {command: up}
      show_name: false
      hold_action:
        action: perform-action
        perform_action: remote.send_command
        target: {entity_id: remote.pioneer_vsx_921_remote}
        data: {command: up, num_repeats: 5}
    - type: button
      icon: mdi:information-outline
      icon_height: 48px
      tap_action:
        action: perform-action
        perform_action: remote.send_command
        target: {entity_id: remote.pioneer_vsx_921_remote}
        data: {command: status}
      show_name: true
      name: Status
    - type: button
      icon: mdi:arrow-left-bold
      icon_height: 48px
      tap_action:
        action: perform-action
        perform_action: remote.send_command
        target: {entity_id: remote.pioneer_vsx_921_remote}
        data: {command: left}
      show_name: false
      hold_action:
        action: perform-action
        perform_action: remote.send_command
        target: {entity_id: remote.pioneer_vsx_921_remote}
        data: {command: left, num_repeats: 5}
    - type: button
      icon: mdi:checkbox-blank-circle
      icon_height: 48px
      tap_action:
        action: perform-action
        perform_action: remote.send_command
        target: {entity_id: remote.pioneer_vsx_921_remote}
        data: {command: ok}
      show_name: true
      name: OK
    - type: button
      icon: mdi:arrow-right-bold
      icon_height: 48px
      tap_action:
        action: perform-action
        perform_action: remote.send_command
        target: {entity_id: remote.pioneer_vsx_921_remote}
        data: {command: right}
      show_name: false
      hold_action:
        action: perform-action
        perform_action: remote.send_command
        target: {entity_id: remote.pioneer_vsx_921_remote}
        data: {command: right, num_repeats: 5}
    - type: button
      icon: mdi:keyboard-return
      icon_height: 48px
      tap_action:
        action: perform-action
        perform_action: remote.send_command
        target: {entity_id: remote.pioneer_vsx_921_remote}
        data: {command: back}
      show_name: true
      name: Back
    - type: button
      icon: mdi:arrow-down-bold
      icon_height: 48px
      tap_action:
        action: perform-action
        perform_action: remote.send_command
        target: {entity_id: remote.pioneer_vsx_921_remote}
        data: {command: down}
      show_name: false
      hold_action:
        action: perform-action
        perform_action: remote.send_command
        target: {entity_id: remote.pioneer_vsx_921_remote}
        data: {command: down, num_repeats: 5}
    - type: button
      icon: mdi:close
      icon_height: 48px
      tap_action:
        action: perform-action
        perform_action: remote.send_command
        target: {entity_id: remote.pioneer_vsx_921_remote}
        data: {command: exit}
      show_name: true
      name: Exit
  - type: grid
    columns: 2
    square: false
    cards:
    - type: button
      icon: mdi:tune-vertical
      icon_height: 48px
      tap_action:
        action: perform-action
        perform_action: remote.send_command
        target: {entity_id: remote.pioneer_vsx_921_remote}
        data: {command: audio_settings}
      show_name: true
      name: Audio
    - type: button
      icon: mdi:television
      icon_height: 48px
      tap_action:
        action: perform-action
        perform_action: remote.send_command
        target: {entity_id: remote.pioneer_vsx_921_remote}
        data: {command: video_settings}
      show_name: true
      name: Video
    - type: button
      icon: mdi:video-input-hdmi
      icon_height: 48px
      tap_action:
        action: perform-action
        perform_action: remote.send_command
        target: {entity_id: remote.pioneer_vsx_921_remote}
        data: {command: hdmi_settings}
      show_name: true
      name: HDMI
    - type: button
      icon: mdi:speaker-multiple
      icon_height: 48px
      tap_action:
        action: perform-action
        perform_action: remote.send_command
        target: {entity_id: remote.pioneer_vsx_921_remote}
        data: {command: channel_levels}
      show_name: true
      name: Speaker levels
```

</details>

| Computer (after pressing *Nachtmodus*) |
|---|
| ![Example dashboard](docs/screenshots/dashboard_de.png) |

The *Volume up/down* buttons also work elsewhere, for example in the Home Assistant phone app's widgets: `button.pioneer_vsx_921_volume_up` and `button.pioneer_vsx_921_volume_down`.

### Hearing modes: movie night and night mode

The receiver has several settings that shape the sound (explained [below](#the-receivers-features-explained)). A script switches several of them at once, so one tap gives you a "hearing mode":

- **Movie night**: the Blu-ray input, the full-range speaker calibration, full dynamics, a comfortable volume.
- **Night mode**: a calibration with less bass, compressed dynamics (explosions quieter, whispers louder), clearer dialogue, lower volume.

Prepare the MCACC memories on the receiver first (see [MCACC](#mcacc-speaker-calibration)), name them "Movie" and "Night" in the options, then add these scripts (*Settings → Automations & scenes → Scripts → Add script → ⋮ → Edit in YAML*, one script each, or in `scripts.yaml`):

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

### Remote control and setup menus

The receiver shows its menus on the TV (and many of them on its front display). The **Remote** entity sends the same keys as the receiver's own remote, so you can use these menus from your phone, like in the AVRpi app:

| Key | What it does |
|---|---|
| `up`, `down`, `left`, `right`, `ok`, `back` | Move through a menu, choose, go back one level. |
| `home_menu` | The setup menu: Auto MCACC (calibration), Manual MCACC, data management, system setup (speakers, inputs, network). |
| `status` | Shows the input signal and settings on the front display. |
| `audio_settings` | Quick menu for sound settings: MCACC memory, equalizer, dialog enhancement, dynamic range compression and more. |
| `video_settings` | Quick menu for picture settings (models with video processing). |
| `hdmi_settings` | HDMI output settings. |
| `channel_levels` | Adjust the level of single speakers for the moment, e.g. the centre speaker for clearer dialogue. |
| `exit` | Leave the menus. |

The example dashboard has a page with all of them ([above](#an-example-dashboard)); hold an arrow to move five steps. Its first card shows the receiver's display, so you can follow simple menus even with the TV off. In automations and scripts:

```yaml
action: remote.send_command
target: { entity_id: remote.pioneer_vsx_921_remote }
data:
  command: [home_menu, down, down, ok] # several keys, one after another
  delay_secs: 0.5 # pause between keys (default 0.4)
```

Which menus exist depends on the model; keys without a function on yours do nothing. The remote entity's on/off switches the receiver like the media player.

### Now playing

On network inputs (internet radio, media server, favourites, AirPlay, Spotify Connect), USB/iPod and the Bluetooth adapter, the media player shows what the receiver's display shows (station, track) and offers play, pause, stop, next and previous. On the tuner, *next*/*previous* step through the presets. The **Display** sensor shows the display text on every input.

- The receiver doesn't report whether it is paused. The media player shows *paused* after a pause or stop from Home Assistant and *playing* otherwise.
- The receiver's display has 14 characters, so long text scrolls there. The integration puts it back together and shows it in full after it has scrolled through once.
- Volume messages that flash up on the display are ignored; volume has entities of its own.

![Now playing](docs/screenshots/now_playing.png)

### Zone 2

Zone 2 is a second room with its own speakers, powered by the receiver (on the VSX-921, speaker terminals assigned to *ZONE 2* under *Speaker System*). It can play a different input than the main room, at its own volume.

Switch it on in the options (*Zone 2*, only shown if your receiver has one). It then appears as a sub-device "Zone 2" of the receiver, which you can place in another area, with a media player (power, volume, mute, input), *Volume up/down* buttons and volume in dB. It has its own volume ceiling. If you don't use zone 2, leave it off; nothing about it shows up.

## The receiver's features explained

### MCACC (speaker calibration)

**MCACC** (Multi-Channel ACoustic Calibration) is Pioneer's automatic room calibration. You put the supplied microphone at your listening position and start *Auto MCACC* from the home menu. The receiver plays test tones and measures each speaker's distance, size and level and how the room colours the sound, then sets delays, levels and an equalizer to match. The result is stored in one of six **MCACC memories** (M1–M6).

Several memories are useful because each can sound different:
- **Different listening positions**: calibrate M1 at the sofa and M2 at the desk.
- **Different tastes**: copy M1 to M2 (*home menu → MCACC data management*), then lower the subwoofer level and the bass in M2 (*Manual MCACC*) for a "Night" memory.

Switching the memory switches the whole calibration at once, which is why it is the heart of the [hearing modes](#hearing-modes-movie-night-and-night-mode). Name the memories you use in the options; Home Assistant then offers "Movie" and "Night" instead of M1 and M2.

### Listening mode

How the receiver turns the incoming sound into sound from your speakers:

| Mode | What it does | Good for |
|---|---|---|
| Auto Surround | Plays stereo as stereo and surround as surround. | Everyday use. |
| Auto Level Control | Evens out loudness jumps between programmes, adverts and songs. | TV, playlists. |
| Direct | Plays the signal with as little processing as possible, but keeps the MCACC calibration. | Music, films. |
| Pure Direct | No processing at all (also no calibration); some circuits are switched off. | Music purists. |
| Stereo | Only the two front speakers (and the subwoofer). | Music. |
| Standard | Spreads a stereo source over all speakers (Dolby Pro Logic, DTS Neo:6). | Stereo TV, older films. |
| Extended Stereo | Stereo from all speakers at once. | Background music, parties. |
| Action, Drama, Sci-Fi, Advanced Game, Sports, Classical, … | Sound effects that simulate rooms or suit a genre. Add them under *Listening modes to offer*. | Taste. |

The receiver only accepts modes that fit the current signal; others are hidden from the list.

![Listening modes to offer](docs/screenshots/options_listening_modes.png)

### Other sound settings

- **Dynamic range compression**: makes loud parts quieter and quiet parts louder, so you can hear dialogue without explosions waking the house. *Max* is the night setting, *Off* the cinema setting, *Auto* lets the soundtrack decide. Works on Dolby and DTS soundtracks (films), not on stereo music.
- **Dialog enhancement**: makes voices stand out from music and effects. *Flat* is neutral, +1 to +4 increasingly stronger.
- **Sleep timer**: switches the receiver off after 30, 60 or 90 minutes.
- **Tone control** (hidden by default): on applies the bass and treble set on the receiver; off bypasses them.
- **Speakers A/B** (hidden by default): only for a second pair of speakers on the receiver's *Speaker B* terminals. B (or A+B) plays the same as the main room in stereo. *Off* silences all speakers (headphones only), which can look like a fault, which is why it is hidden.
- **Display brightness** (hidden by default): the front display's brightness. The receiver can't report it, so Home Assistant shows the last value it set.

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

## Reference

### Entities

| Entity | Description |
|---|---|
| `media_player.pioneer_vsx_921` | Main zone: power, volume (0–100 % of the ceiling), mute, input, listening mode. On network, USB and Bluetooth inputs and the tuner also media controls and the station/track as title (state *playing*/*paused*). |
| `button.pioneer_vsx_921_volume_up` / `_volume_down` | One volume step up or down (never past the ceiling). |
| `number.pioneer_vsx_921_volume` | Volume in dB (−80 dB … ceiling, 0.5 dB steps). Shows the last known volume in standby; changing it then is refused. |
| `remote.pioneer_vsx_921_remote` | Remote keys for the receiver's menus (`remote.send_command`); on/off switches the receiver. |
| `sensor.pioneer_vsx_921_display` | The front-panel text (input, station, track, menu). *Unknown* in standby. |
| `select.pioneer_vsx_921_input` | Input (same list as the media player). |
| `select.pioneer_vsx_921_listening_mode` | Listening mode (same list as the media player). |
| `select.pioneer_vsx_921_mcacc_memory` | MCACC memory, by the names from the options. *Unknown* if a memory without a name is active. |
| `select.pioneer_vsx_921_dynamic_range_compression` | `off`, `auto`, `mid`, `max`. |
| `select.pioneer_vsx_921_dialog_enhancement` | `off`, `flat`, `up_1` … `up_4`. |
| `select.pioneer_vsx_921_sleep_timer` | `off`, `30_min`, `60_min`, `90_min`. While a timer runs, it shows the setting it counts down from. |
| `select.pioneer_vsx_921_radio_preset` | Radio preset, by the names from the options. Selecting one switches to the tuner. *Unknown* when not listening to the tuner. |
| `select.pioneer_vsx_921_speakers` | *Hidden by default.* `off`, `a`, `b`, `a_b`. |
| `select.pioneer_vsx_921_display_brightness` | *Hidden by default.* `brightest`, `bright`, `dark`, `off`. |
| `switch.pioneer_vsx_921_tone_control` | *Hidden by default.* On: bass and treble as set on the receiver. Off: tone bypass. |
| `media_player.pioneer_vsx_921_zone_2`, `button.…_zone_2_volume_up`/`_down`, `number.…_zone_2_volume` | *Only with zone 2 switched on.* Power, volume (with its own ceiling), mute and input of zone 2. |

- In automations, select options are the values in the right column (e.g. `max`, `up_2`); the interface shows them translated ("Maximum", "+2"). Listening modes, MCACC memories and radio presets are selected by the names shown.
- The entity IDs above are the English ones; Home Assistant derives them from your language when the integration is added.
- All commands except power need the receiver switched on. In standby they fail with a clear message, so an automation should call `media_player.turn_on` first (and wait a few seconds). In standby, the selects show *unknown*.

### Automation examples

```yaml

### Music Assistant (Spotify Connect, AirPlay)

[Music Assistant](https://www.music-assistant.io/) streams Spotify, internet radio and your music library to the receiver over AirPlay. To make it switch the receiver on and respect the volume ceiling:

1. In Music Assistant, add the **Home Assistant** plugin (*Settings → Plugins*) with your Home Assistant URL and a long-lived access token.
2. In the receiver's player settings in Music Assistant, set **Power control** and **Volume control** to `media_player.pioneer_vsx_921`. Music Assistant then switches the receiver on before playing, and its volume goes through this integration: 100 % in Music Assistant equals the ceiling.

AirPlay can otherwise set the receiver's volume directly, past the ceiling. Also set the receiver's own *Volume Limit* (see [the volume ceiling](#the-volume-ceiling)).

To switch the receiver off after Music Assistant has stopped playing for a while (Music Assistant knows when playback really stops; the receiver does not report it):

```yaml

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
- **Cannot switch on**: switch on *Network Standby* on the receiver.
- **A setting shows "unavailable"**: your model doesn't have it.
- **Debug logs**: *Settings → Devices & services → Pioneer AVR (AVRpi) → ⋮ → Enable debug logging*.
- **Diagnostics**: *⋮ → Download diagnostics*. The model, firmware and what the receiver reported (including the last display frames), with address and MAC removed. Attach it to an [issue](https://github.com/colfes/AVRpi-homeassistant/issues).
- **The display sensor shows parts of a text, or changes often**: please send diagnostics while that happens; the last 30 display frames in it show how your model scrolls.

## Roadmap

Possible next steps: checks against more real receivers (please send diagnostics), zone 3 and HDZone, channel levels as entities, and track details (artist, album) on models that report them.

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
