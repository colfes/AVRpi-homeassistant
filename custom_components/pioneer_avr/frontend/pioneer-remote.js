// Remote control for Pioneer receivers: a dashboard card and a sidebar page.
//
// Served by the integration (see panel.py) and loaded on every page, so the
// card is in the card picker without installing anything. Plain custom
// elements, no build step and no imports: Home Assistant's own elements
// (ha-card, ha-icon, ha-menu-button) are used where they exist.
//
// The card finds the receiver's entities by device, so it works whatever the
// entity IDs are (they depend on language and area):
//
//   type: custom:pioneer-remote-card          # the first Pioneer receiver
//   type: custom:pioneer-remote-card
//   entity: media_player.pioneer_vsx_921      # or pick one by any of its entities
//
// Keys are sent with remote.send_command; volume and power go through the
// media player, so the volume ceiling applies as everywhere else.

const DOMAIN = "pioneer_avr";

const TEXTS = {
  en: {
    menu: "Menu",
    status: "Status",
    ok: "OK",
    back: "Back",
    exit: "Exit",
    up: "Up",
    down: "Down",
    left: "Left",
    right: "Right",
    audio_settings: "Audio",
    video_settings: "Video",
    hdmi_settings: "HDMI",
    channel_levels: "Speaker levels",
    power: "On/off",
    mute: "Mute",
    muted: "muted",
    volume_up: "Volume up",
    volume_down: "Volume down",
    standby: "Standby",
    unavailable: "Not available",
    not_found: "No Pioneer receiver found. Is the Pioneer AVR (AVRpi) integration set up?",
    card_name: "Pioneer remote",
    card_description: "Arrow keys, menus, volume and display text of a Pioneer receiver.",
  },
  de: {
    menu: "Menü",
    status: "Status",
    ok: "OK",
    back: "Zurück",
    exit: "Schließen",
    up: "Hoch",
    down: "Runter",
    left: "Links",
    right: "Rechts",
    audio_settings: "Audio",
    video_settings: "Video",
    hdmi_settings: "HDMI",
    channel_levels: "Kanalpegel",
    power: "Ein/Aus",
    mute: "Stumm",
    muted: "stumm",
    volume_up: "Lauter",
    volume_down: "Leiser",
    standby: "Standby",
    unavailable: "Nicht verfügbar",
    not_found: "Kein Pioneer-Receiver gefunden. Ist die Integration Pioneer AVR (AVRpi) eingerichtet?",
    card_name: "Pioneer Fernbedienung",
    card_description: "Pfeiltasten, Menüs, Lautstärke und Display-Text eines Pioneer-Receivers.",
  },
};

function texts(language) {
  return TEXTS[(language || "en").split("-")[0]] || TEXTS.en;
}

// Keys of the 3x3 pad. "repeat": held down, the key repeats like on a remote.
const PAD = [
  { key: "home_menu", icon: "mdi:home", text: "menu" },
  { key: "up", icon: "mdi:chevron-up", repeat: true, big: true },
  { key: "status", icon: "mdi:information-outline", text: "status" },
  { key: "left", icon: "mdi:chevron-left", repeat: true, big: true },
  { key: "ok", text: "ok", ok: true },
  { key: "right", icon: "mdi:chevron-right", repeat: true, big: true },
  { key: "back", icon: "mdi:keyboard-return", text: "back" },
  { key: "down", icon: "mdi:chevron-down", repeat: true, big: true },
  { key: "exit", icon: "mdi:close", text: "exit" },
];

const MENUS = [
  { key: "audio_settings", icon: "mdi:tune-vertical" },
  { key: "video_settings", icon: "mdi:television" },
  { key: "hdmi_settings", icon: "mdi:video-input-hdmi" },
  { key: "channel_levels", icon: "mdi:speaker-multiple" },
];

const REPEAT_DELAY_MS = 400;
const REPEAT_EVERY_MS = 220;
const REPEAT_MAX = 50; // like the remote entity's limit per call

// The receiver's main device and its entities, from the entity registry.
function findReceiver(hass, config) {
  const entries = Object.values(hass.entities || {}).filter((e) => e.platform === DOMAIN);
  let deviceId = config.device_id;
  if (!deviceId && config.entity) {
    deviceId = hass.entities?.[config.entity]?.device_id;
  }
  if (!deviceId) {
    // The main zone's device is the one with the remote entity.
    deviceId = entries.find((e) => e.entity_id.startsWith("remote."))?.device_id;
  }
  if (!deviceId) return null;
  const found = { deviceId };
  for (const e of entries) {
    if (e.device_id !== deviceId) continue;
    const domain = e.entity_id.split(".")[0];
    if (domain === "media_player") found.player = e.entity_id;
    else if (domain === "remote") found.remote = e.entity_id;
    else if (domain === "sensor" && e.translation_key === "display") found.display = e.entity_id;
    else if (domain === "number" && e.translation_key === "volume_db") found.volume = e.entity_id;
  }
  return found.remote ? found : null;
}

const STYLE = `
  :host { display: block; }
  ha-card, .card { padding: 16px; box-sizing: border-box; }
  .screen {
    display: grid; grid-template-columns: 1fr auto; gap: 4px 12px; align-items: center;
    padding: 12px 14px; border-radius: 12px; margin-bottom: 16px;
    background: var(--secondary-background-color, #f2f2f2);
  }
  .display {
    font-family: ui-monospace, "SF Mono", Menlo, Consolas, monospace;
    font-size: 1.35rem; letter-spacing: 0.04em; min-height: 1.6em;
    overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
    color: var(--primary-text-color);
  }
  .info { grid-column: 1; font-size: 0.9rem; color: var(--secondary-text-color); min-height: 1.2em; }
  .power { grid-column: 2; grid-row: 1 / span 2; }
  button {
    font: inherit; color: var(--primary-text-color); cursor: pointer;
    display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 2px;
    border: none; border-radius: 14px; min-height: 64px; padding: 6px;
    background: var(--card-background-color, #fff);
    box-shadow: inset 0 0 0 1px var(--divider-color, rgba(0,0,0,0.12));
    -webkit-tap-highlight-color: transparent; touch-action: manipulation;
    user-select: none; -webkit-user-select: none; -webkit-touch-callout: none;
    transition: background 0.1s;
  }
  button:active, button.held { background: var(--secondary-background-color, #e6e6e6); }
  button:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
  button[disabled] { opacity: 0.35; cursor: default; }
  button .label { font-size: 0.8rem; color: var(--secondary-text-color); }
  button.big ha-icon { --mdc-icon-size: 40px; }
  button.ok {
    border-radius: 50%; aspect-ratio: 1; justify-self: center; width: 100%; max-width: 96px;
    background: var(--primary-color); color: var(--text-primary-color, #fff);
    box-shadow: none; font-weight: 600; font-size: 1.1rem;
  }
  button.ok:active, button.ok.held { filter: brightness(0.9); }
  button.power {
    min-height: 48px; width: 48px; border-radius: 50%; padding: 0;
  }
  button.power.on { color: var(--state-active-color, var(--primary-color)); }
  .pad { display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; align-items: center; }
  .row { display: grid; gap: 10px; margin-top: 16px; }
  .volume { grid-template-columns: 1fr 1fr 1fr; }
  .menus { grid-template-columns: repeat(4, 1fr); }
  .menus button { min-height: 56px; }
  .message { color: var(--secondary-text-color); padding: 8px 0; }
`;

class PioneerRemoteCard extends HTMLElement {
  setConfig(config) {
    this._config = config || {};
    this._receiver = undefined; // found again with the next hass
    if (this._hass) this._update();
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (first || this._receiver === undefined || this._receiver === null) {
      this._receiver = findReceiver(hass, this._config || {});
    }
    this._update();
  }

  getCardSize() {
    return 9;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6, rows: "auto" };
  }

  static getStubConfig() {
    return {};
  }

  disconnectedCallback() {
    this._stopRepeat();
  }

  _t() {
    return texts(this._hass?.locale?.language || this._hass?.language);
  }

  _render() {
    const t = this._t();
    const root = this.shadowRoot || this.attachShadow({ mode: "open" });
    const card = customElements.get("ha-card") ? "ha-card" : "div";
    const icon = (name) => `<ha-icon icon="${name}"></ha-icon>`;
    const key = (k) => {
      const classes = [k.big ? "big" : "", k.ok ? "ok" : ""].join(" ");
      const label = t[k.text || k.key];
      const content = k.ok ? label : `${k.icon ? icon(k.icon) : ""}${k.text ? `<span class="label">${label}</span>` : ""}`;
      return `<button class="${classes}" data-key="${k.key}" ${k.repeat ? "data-repeat" : ""}
        aria-label="${t[k.text || k.key]}" title="${t[k.text || k.key]}">${content}</button>`;
    };
    root.innerHTML = `
      <style>${STYLE}</style>
      <${card} class="card">
        <div class="screen">
          <div class="display" id="display"></div>
          <div class="info" id="info"></div>
          <button class="power" data-action="power" aria-label="${t.power}" title="${t.power}">${icon("mdi:power")}</button>
        </div>
        <div class="pad">${PAD.map(key).join("")}</div>
        <div class="row volume">
          <button class="big" data-action="volume_down" data-repeat aria-label="${t.volume_down}" title="${t.volume_down}">${icon("mdi:volume-minus")}</button>
          <button data-action="mute" aria-label="${t.mute}" title="${t.mute}">${icon("mdi:volume-off")}<span class="label">${t.mute}</span></button>
          <button class="big" data-action="volume_up" data-repeat aria-label="${t.volume_up}" title="${t.volume_up}">${icon("mdi:volume-plus")}</button>
        </div>
        <div class="row menus">${MENUS.map((m) => `<button data-key="${m.key}" aria-label="${t[m.key]}" title="${t[m.key]}">${icon(m.icon)}<span class="label">${t[m.key]}</span></button>`).join("")}</div>
      </${card}>`;
    if (!this._listening) {
      this._listening = true;
      root.addEventListener("pointerdown", (ev) => this._onPointerDown(ev));
      root.addEventListener("click", (ev) => this._onClick(ev));
      root.addEventListener("contextmenu", (ev) => {
        if (ev.target.closest?.("button")) ev.preventDefault(); // long press on phones
      });
    }
    this._language = this._hass?.locale?.language || this._hass?.language;
  }

  _renderMessage(text) {
    const root = this.shadowRoot || this.attachShadow({ mode: "open" });
    const card = customElements.get("ha-card") ? "ha-card" : "div";
    root.innerHTML = `<style>${STYLE}</style><${card} class="card"><div class="message"></div></${card}>`;
    root.querySelector(".message").textContent = text;
    this._rendered = false;
  }

  _update() {
    const hass = this._hass;
    if (!hass) return;
    const t = this._t();
    if (!this._receiver) {
      this._renderMessage(t.not_found);
      return;
    }
    const language = hass.locale?.language || hass.language;
    if (!this._rendered || language !== this._language) {
      this._render();
      this._rendered = true;
    }
    const { player, display, volume } = this._receiver;
    const playerState = hass.states[player];
    const state = playerState?.state;
    const on = state !== undefined && state !== "off" && state !== "unavailable" && state !== "unknown";
    const available = state !== undefined && state !== "unavailable";

    const root = this.shadowRoot;
    let text;
    if (!available) text = t.unavailable;
    else if (!on) text = t.standby;
    else {
      const shown = hass.states[display]?.state;
      text = shown && shown !== "unknown" && shown !== "unavailable" ? shown : "";
    }
    root.getElementById("display").textContent = text || " ";

    const info = [];
    if (on) {
      const source = playerState.attributes.source;
      if (source) info.push(source);
      const db = Number(hass.states[volume]?.state);
      if (Number.isFinite(db)) {
        info.push(`${db.toLocaleString(language, { minimumFractionDigits: 1, maximumFractionDigits: 1 })} dB`);
      }
      if (playerState.attributes.is_volume_muted) info.push(t.muted);
    }
    root.getElementById("info").textContent = info.join(" · ") || " ";

    for (const button of root.querySelectorAll("button")) {
      const power = button.dataset.action === "power";
      button.disabled = power ? !available : !on;
      if (power) button.classList.toggle("on", on);
    }
    const mute = root.querySelector('[data-action="mute"] ha-icon');
    if (mute) mute.setAttribute("icon", playerState?.attributes?.is_volume_muted ? "mdi:volume-off" : "mdi:volume-high");
  }

  // Buttons that repeat start on pointerdown (to hold them); the others,
  // and keyboard presses of any button, act on click.
  _onPointerDown(ev) {
    const button = ev.target.closest?.("button[data-repeat]");
    if (!button || button.disabled || ev.button > 0) return;
    ev.preventDefault();
    this._stopRepeat();
    button.setPointerCapture?.(ev.pointerId);
    button.classList.add("held");
    this._press(button);
    let count = 1;
    const stop = () => this._stopRepeat();
    for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) {
      button.addEventListener(type, stop, { once: true });
    }
    this._repeat = {
      button,
      timer: setTimeout(() => {
        this._repeat.timer = setInterval(() => {
          if (++count > REPEAT_MAX || button.disabled) return this._stopRepeat();
          if (!this._busy) this._press(button); // no backlog after letting go
        }, REPEAT_EVERY_MS);
      }, REPEAT_DELAY_MS),
    };
  }

  _stopRepeat() {
    if (!this._repeat) return;
    clearTimeout(this._repeat.timer);
    clearInterval(this._repeat.timer);
    this._repeat.button.classList.remove("held");
    this._repeat = undefined;
  }

  _onClick(ev) {
    const button = ev.target.closest?.("button");
    if (!button || button.disabled) return;
    if (button.hasAttribute("data-repeat") && ev.detail !== 0) return; // done on pointerdown
    this._press(button);
  }

  _press(button) {
    const { key, action } = button.dataset;
    const { player, remote } = this._receiver;
    this.dispatchEvent(new CustomEvent("haptic", { detail: "light", bubbles: true, composed: true }));
    if (key) return this._call("remote", "send_command", { entity_id: remote, command: key });
    const attributes = this._hass.states[player]?.attributes || {};
    switch (action) {
      case "power":
        return this._call("media_player", button.classList.contains("on") ? "turn_off" : "turn_on", { entity_id: player });
      case "mute":
        return this._call("media_player", "volume_mute", { entity_id: player, is_volume_muted: !attributes.is_volume_muted });
      case "volume_up":
      case "volume_down":
        return this._call("media_player", action, { entity_id: player });
    }
  }

  async _call(domain, service, data) {
    this._busy = true;
    try {
      await this._hass.callService(domain, service, data);
    } catch (err) {
      this._stopRepeat();
      this.dispatchEvent(
        new CustomEvent("hass-notification", {
          detail: { message: err?.message || String(err) },
          bubbles: true,
          composed: true,
        }),
      );
    } finally {
      this._busy = false;
    }
  }
}

// The sidebar page: a toolbar like Home Assistant's own pages, then the card.
class PioneerRemotePanel extends HTMLElement {
  set hass(hass) {
    this._hass = hass;
    this._update();
  }

  set narrow(narrow) {
    this._narrow = narrow;
    this._update();
  }

  set panel(panel) {
    this._panel = panel;
    this._update();
  }

  _update() {
    if (!this._hass || !this._panel) return;
    if (!this._card) {
      const root = this.attachShadow({ mode: "open" });
      root.innerHTML = `
        <style>
          :host { display: block; min-height: 100vh; background: var(--primary-background-color); }
          .toolbar {
            display: flex; align-items: center; gap: 4px; height: var(--header-height, 56px);
            padding: 0 12px; box-sizing: border-box; font-size: 20px;
            background: var(--app-header-background-color, var(--primary-color));
            color: var(--app-header-text-color, var(--text-primary-color, #fff));
            border-bottom: var(--app-header-border-bottom, none);
          }
          .title { margin-left: 12px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
          .content { max-width: 440px; margin: 0 auto; padding: 16px; }
        </style>
        <div class="toolbar"><ha-menu-button></ha-menu-button><div class="title"></div></div>
        <div class="content"></div>`;
      this._card = document.createElement("pioneer-remote-card");
      this._card.setConfig({ device_id: this._panel.config?.device_id });
      root.querySelector(".content").appendChild(this._card);
    }
    const menu = this.shadowRoot.querySelector("ha-menu-button");
    menu.hass = this._hass;
    menu.narrow = this._narrow;
    this.shadowRoot.querySelector(".title").textContent = this._panel.config?.title || this._panel.title || "Pioneer";
    this._card.hass = this._hass;
  }
}

if (!customElements.get("pioneer-remote-card")) {
  customElements.define("pioneer-remote-card", PioneerRemoteCard);
  customElements.define("pioneer-remote-panel", PioneerRemotePanel);
  // Name and description are read when the card picker opens, by then the
  // page has its language (it may not have it yet while this script loads).
  const language = () => document.querySelector("home-assistant")?.hass?.language || document.documentElement.lang;
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "pioneer-remote-card",
    get name() {
      return texts(language()).card_name;
    },
    get description() {
      return texts(language()).card_description;
    },
    preview: true,
    documentationURL: "https://github.com/colfes/AVRpi-homeassistant#remote-control-and-setup-menus",
  });
}
