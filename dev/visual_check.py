"""Click through the test instance's UI and take screenshots.

Run inside the Playwright image with host networking (see
dev/test-instance.sh up first):

    docker run --rm --network host -v "$PWD:/work" -w /work \
      mcr.microsoft.com/playwright/python:v1.65.2-noble python dev/visual_check.py <step>

Steps: setup (add the integration via its config flow), views (screenshots of
device page, dashboard and more-info dialogs), and more; see ``main()``. Screenshots go to
dev/screenshots/. Reads the login from dev/.credentials.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

DEV = Path(__file__).parent
SHOTS = DEV / "screenshots"
CREDS = dict(
    line.split("=", 1) for line in (DEV / ".credentials").read_text().split() if "=" in line
)
URL = CREDS["HA_URL"]


def shot(page: Page, name: str) -> None:
    """Save a screenshot after the UI has settled."""
    page.wait_for_timeout(1500)
    page.screenshot(path=SHOTS / f"{name}.png")
    print("screenshot", name)


def login(page: Page) -> None:
    """Log in with the generated test credentials."""
    page.goto(URL)
    page.get_by_role("textbox", name=re.compile("Username|Benutzername")).fill(CREDS["HA_USER"])
    page.get_by_role("textbox", name=re.compile("Password|Passwort")).fill(CREDS["HA_PASSWORD"])
    page.get_by_role("button", name=re.compile("Log in|Anmelden")).click()
    page.wait_for_url(lambda url: "/auth/" not in url, timeout=30000)
    page.wait_for_timeout(3000)


def setup(page: Page) -> None:
    """Add the integration through its config flow, like a user would."""
    page.goto(f"{URL}/config/integrations/dashboard/add?domain=pioneer_avr")
    page.get_by_role("button", name="OK").click()  # "Do you want to set up ...?"
    host = page.get_by_role("textbox", name=re.compile("^Host"))
    host.wait_for(timeout=30000)
    shot(page, "01_config_flow_form")
    host.fill("receiver")
    page.get_by_role("button", name="Submit").click()
    page.get_by_text("Name and assign").wait_for(timeout=30000)
    shot(page, "02_config_flow_done")
    page.get_by_role("button", name="Skip and finish").click()


def device_page(page: Page) -> None:
    """Open the receiver's device page."""
    page.goto(f"{URL}/config/integrations/integration/pioneer_avr")
    page.get_by_text(re.compile(r"\d devices?")).first.click()
    if "/config/devices/dashboard" in page.url or page.get_by_text("Zone 2").count():
        page.get_by_text("Pioneer VSX-921", exact=True).first.click()  # 2 devices: a list
    page.get_by_text("Controls").wait_for(timeout=30000)


def views(page: Page) -> None:
    """Screenshot the integration and device pages."""
    page.goto(f"{URL}/config/integrations/integration/pioneer_avr")
    shot(page, "03_integration_page")
    device_page(page)
    shot(page, "04_device_page")


def power_on(page: Page) -> None:
    """Switch the receiver on from the device page."""
    device_page(page)
    controls = page.locator("ha-card", has_text="Controls")
    controls.get_by_role("button", name=re.compile("turn on|power", re.I)).first.click()
    page.get_by_text("On", exact=True).or_(page.get_by_text("Idle")).first.wait_for(timeout=15000)
    shot(page, "05_device_page_on")


def more_info(page: Page, name: str, entity_id: str = "media_player.pioneer_vsx_921") -> None:
    """Open an entity's dialog (via the URL parameter) and screenshot it."""
    page.goto(f"{URL}/config/integrations/integration/pioneer_avr?more-info-entity-id={entity_id}")
    page.get_by_role("dialog").wait_for(timeout=15000)
    shot(page, name)


def select_source(page: Page) -> None:
    """Pick the DVD input and the Extended Stereo mode in the dialog."""
    more_info(page, "06_more_info")
    dialog = page.get_by_role("dialog")
    dialog.get_by_role("button").filter(has=page.locator("[path], ha-svg-icon")).nth(0)
    page.mouse.click(528, 580)  # input button (layout of the 1280x900 dialog)
    shot(page, "07_source_menu")
    page.get_by_text("DVD", exact=True).last.click()
    page.wait_for_timeout(1500)
    page.mouse.click(635, 580)  # sound mode button
    shot(page, "08_sound_mode_menu")
    page.get_by_text("Extended Stereo", exact=True).last.click()
    shot(page, "09_more_info_after_select")


def slider_max(page: Page) -> None:
    """Drag the dialog's volume slider all the way up (should stop at the ceiling)."""
    more_info(page, "12_more_info_before_drag")
    page.mouse.move(713, 516)
    page.mouse.down()
    page.mouse.move(900, 516, steps=10)
    page.mouse.up()
    shot(page, "13_more_info_slider_max")


def options(page: Page) -> None:
    """Open the options dialog (volume ceiling) from the integration page."""
    page.goto(f"{URL}/config/integrations/integration/pioneer_avr")
    page.wait_for_timeout(2000)
    page.mouse.click(1159, 330)  # "Configure" cog of the entry (1280x900 layout)
    page.get_by_role("dialog").wait_for(timeout=15000)
    shot(page, "14_options_ceiling")


def options_apply(page: Page) -> None:
    """Hide the DVD input and lower the ceiling to -20 dB via the options dialog."""
    options(page)
    ceiling = page.get_by_role("spinbutton", name=re.compile("Volume ceiling"))
    ceiling.fill("-20")
    page.mouse.click(384, 453)  # "DVD" checkbox (1280x900 layout)
    page.get_by_role("button", name="Submit").click()
    page.wait_for_timeout(2000)
    more_info(page, "17_more_info_after_options")
    page.mouse.click(528, 580)  # input button
    shot(page, "18_source_menu_without_dvd")
    page.keyboard.press("Escape")
    more_info(page, "19_volume_db_ceiling_20", "number.pioneer_vsx_921_volume")


def standby_error(page: Page) -> None:
    """With the receiver in standby, try to change the dB volume: expect a clear error."""
    more_info(page, "15_volume_db_standby", "number.pioneer_vsx_921_volume")
    page.mouse.click(700, 152)  # somewhere on the slider
    page.get_by_text("standby", exact=False).first.wait_for(timeout=15000)
    shot(page, "16_standby_error")


def after_panel(page: Page) -> None:
    """Screenshot after the receiver was changed outside Home Assistant."""
    device_page(page)
    shot(page, "10_device_page_after_panel")
    more_info(page, "11_volume_db_after_panel", "number.pioneer_vsx_921_volume")


def entities(page: Page) -> None:
    """Screenshot the whole device page with the select and switch entities."""
    page.set_viewport_size({"width": 1280, "height": 1600})
    device_page(page)
    shot(page, "20_device_page_entities")
    page.set_viewport_size({"width": 1280, "height": 900})


def options_names(page: Page) -> None:
    """Name two MCACC memories and two radio presets via the options menu."""
    options(page)
    shot(page, "21_options_menu")
    page.get_by_text("Names of the MCACC memories").click()
    page.get_by_role("textbox", name="Memory M1").wait_for(timeout=15000)
    page.get_by_role("textbox", name="Memory M1").fill("Movie")
    page.get_by_role("textbox", name="Memory M2").fill("Night")
    for memory in range(3, 7):
        page.get_by_role("textbox", name=f"Memory M{memory}").fill("")
    shot(page, "22_options_mcacc")
    page.get_by_role("button", name="Submit").click()
    page.wait_for_timeout(2000)
    options(page)
    page.get_by_text("Names of the radio presets").click()
    presets = page.get_by_role("textbox", name="Presets")
    presets.wait_for(timeout=15000)
    presets.fill("A1 = Radio 1\nA2 = Jazz Radio")
    shot(page, "23_options_tuner")
    page.get_by_role("button", name="Submit").click()
    page.wait_for_timeout(2000)
    more_info(page, "24_mcacc_select", "select.pioneer_vsx_921_mcacc_memory")


PLAYER = "media_player.pioneer_vsx_921"

#: The remote sub-page: just the integration's remote card.
REMOTE_VIEW = {
    "title": "Fernbedienung",
    "path": "remote",
    "subview": True,
    "cards": [{"type": "custom:pioneer-remote-card"}],
}

#: The README's example dashboard (keep both in step).
DASHBOARD = {
    "title": "Receiver",
    "views": [
        {
            "title": "Wohnzimmer",
            "cards": [
                {
                    "type": "tile",
                    "entity": PLAYER,
                    "features_position": "bottom",
                    "features": [
                        {"type": "media-player-volume-buttons"},
                        {"type": "media-player-playback"},
                        {"type": "media-player-source"},
                    ],
                },
                {"type": "tile", "entity": "sensor.pioneer_vsx_921_display"},
                {
                    "type": "tile",
                    "entity": "select.pioneer_vsx_921_mcacc_memory",
                    "features": [{"type": "select-options"}],
                },
                {
                    "type": "entities",
                    "entities": [
                        "select.pioneer_vsx_921_listening_mode",
                        "select.pioneer_vsx_921_dynamic_range_compression",
                        "select.pioneer_vsx_921_dialog_enhancement",
                        "select.pioneer_vsx_921_sleep_timer",
                        "select.pioneer_vsx_921_radio_preset",
                    ],
                },
                {
                    "type": "horizontal-stack",
                    "cards": [
                        {
                            "type": "button",
                            "entity": "script.movie_night",
                            "name": "Filmabend",
                            "tap_action": {"action": "toggle"},
                        },
                        {
                            "type": "button",
                            "entity": "script.night_mode",
                            "name": "Nachtmodus",
                            "tap_action": {"action": "toggle"},
                        },
                        {
                            "type": "button",
                            "icon": "mdi:remote-tv",
                            "name": "Fernbedienung",
                            "tap_action": {
                                "action": "navigate",
                                "navigation_path": "/receiver-test/remote",
                            },
                        },
                    ],
                },
            ],
        },
        REMOTE_VIEW,
    ],
}

SCRIPTS = {
    "movie_night": {
        "alias": "Movie night",
        "icon": "mdi:movie-open",
        "sequence": [
            {
                "action": "media_player.turn_on",
                "target": {"entity_id": "media_player.pioneer_vsx_921"},
            },
            {"delay": {"seconds": 5}},
            {
                "action": "media_player.select_source",
                "target": {"entity_id": "media_player.pioneer_vsx_921"},
                "data": {"source": "BD"},
            },
            {
                "action": "select.select_option",
                "target": {"entity_id": "select.pioneer_vsx_921_mcacc_memory"},
                "data": {"option": "Movie"},
            },
            {
                "action": "select.select_option",
                "target": {"entity_id": "select.pioneer_vsx_921_dynamic_range_compression"},
                "data": {"option": "off"},
            },
            {
                "action": "select.select_option",
                "target": {"entity_id": "select.pioneer_vsx_921_dialog_enhancement"},
                "data": {"option": "off"},
            },
            {
                "action": "number.set_value",
                "target": {"entity_id": "number.pioneer_vsx_921_volume"},
                "data": {"value": -30},
            },
        ],
    },
    "night_mode": {
        "alias": "Night mode",
        "icon": "mdi:weather-night",
        "sequence": [
            {
                "action": "select.select_option",
                "target": {"entity_id": "select.pioneer_vsx_921_mcacc_memory"},
                "data": {"option": "Night"},
            },
            {
                "action": "select.select_option",
                "target": {"entity_id": "select.pioneer_vsx_921_dynamic_range_compression"},
                "data": {"option": "max"},
            },
            {
                "action": "select.select_option",
                "target": {"entity_id": "select.pioneer_vsx_921_dialog_enhancement"},
                "data": {"option": "up_2"},
            },
            {
                "action": "number.set_value",
                "target": {"entity_id": "number.pioneer_vsx_921_volume"},
                "data": {"value": -45},
            },
        ],
    },
}


def dashboard(page: Page) -> None:
    """Create the README's example scripts and dashboard; screenshot it, press night mode."""
    info = page.evaluate(
        """async ({dashboard, scripts}) => {
            const hass = document.querySelector("home-assistant").hass;
            for (const [id, config] of Object.entries(scripts)) {
                await hass.callApi("POST", `config/script/config/${id}`, config);
            }
            const boards = await hass.callWS({type: "lovelace/dashboards/list"});
            if (!boards.some((board) => board.url_path === "receiver-test")) {
                await hass.callWS({
                    type: "lovelace/dashboards/create", url_path: "receiver-test",
                    title: "Receiver", icon: "mdi:audio-video", mode: "storage",
                });
            }
            await hass.callWS({
                type: "lovelace/config/save", url_path: "receiver-test", config: dashboard,
            });
            const states = Object.values(hass.states)
                .filter((s) => s.entity_id.includes("pioneer"))
                .map((s) => `${s.entity_id}=${s.state}`);
            const issues = await hass.callWS({type: "repairs/list_issues"});
            return {states, issues: issues.issues.map((i) => `${i.domain}/${i.issue_id}`)};
        }""",
        {"dashboard": DASHBOARD, "scripts": SCRIPTS},
    )
    print(info)
    page.wait_for_timeout(2000)
    page.set_viewport_size({"width": 1280, "height": 1100})
    page.goto(f"{URL}/receiver-test/0")
    page.wait_for_timeout(4000)
    shot(page, "25_dashboard_de")
    page.get_by_text("Nachtmodus").click()
    page.wait_for_timeout(4000)
    shot(page, "26_dashboard_night_mode_de")


def german(page: Page) -> None:
    """Switch server and user language to German (entity names need a restart after)."""
    page.evaluate(
        """async () => {
            const hass = document.querySelector("home-assistant").hass;
            await hass.callWS({type: "config/core/update", language: "de"});
            await hass.callWS({
                type: "frontend/set_user_data", key: "language",
                value: {language: "de", number_format: "language", time_format: "language"},
            });
        }"""
    )


def options_step(page: Page, menu_item: str) -> None:
    """Open the options and pick ``menu_item`` (English UI)."""
    options(page)
    page.get_by_text(menu_item).click()
    page.wait_for_timeout(2000)


def listening_modes(page: Page) -> None:
    """Offer Action and Drama too, via the options."""
    options_step(page, "Listening modes to offer")
    shot(page, "28_options_listening_modes")
    page.evaluate(
        """async () => {
            const hass = document.querySelector("home-assistant").hass;
            const [entry] = await hass.callWS({type: "config_entries/get", domain: "pioneer_avr"});
            const flow = await hass.callApi("POST", "config/config_entries/options/flow",
                {handler: entry.entry_id});
            await hass.callApi("POST", `config/config_entries/options/flow/${flow.flow_id}`,
                {next_step_id: "listening_modes"});
            await hass.callApi("POST", `config/config_entries/options/flow/${flow.flow_id}`,
                {listening_modes: ["6", "151", "7", "1", "112", "101", "103"]});
        }"""
    )
    page.keyboard.press("Escape")
    more_info(page, "29_listening_modes_select", "select.pioneer_vsx_921_listening_mode")


def zone2(page: Page) -> None:
    """Switch zone 2 on in the options; screenshot both devices."""
    options_step(page, "Zone 2")
    shot(page, "30_options_zone2")
    page.mouse.click(882, 403)  # "Control zone 2" toggle (1280x900 layout)
    page.get_by_role("button", name="Submit").click()
    page.wait_for_timeout(5000)
    page.goto(f"{URL}/config/integrations/integration/pioneer_avr")
    shot(page, "31_integration_page_zone2")
    more_info(page, "32_zone2_player", "media_player.pioneer_vsx_921_zone_2")


def now_playing(page: Page) -> None:
    """Internet radio: the simulator scrolls a title; it should show in full."""
    page.evaluate(
        """async () => {
            const hass = document.querySelector("home-assistant").hass;
            await hass.callService("media_player", "turn_on",
                {entity_id: "media_player.pioneer_vsx_921"});
            await new Promise((r) => setTimeout(r, 3000));
            await hass.callService("media_player", "select_source",
                {entity_id: "media_player.pioneer_vsx_921", source: "INTERNET RADIO"});
        }"""
    )
    page.wait_for_timeout(30000)  # one pass of the scrolling text
    info = page.evaluate(
        """() => {
            const hass = document.querySelector("home-assistant").hass;
            const player = hass.states["media_player.pioneer_vsx_921"];
            return [hass.states["sensor.pioneer_vsx_921_display"].state, player.state,
                    player.attributes.media_title];
        }"""
    )
    print("now playing:", info)
    more_info(page, "33_now_playing")


def remote_pad(page: Page) -> None:
    """Open the remote sub-page on a phone, open the home menu and move down twice."""
    page.set_viewport_size({"width": 412, "height": 915})
    page.goto(f"{URL}/receiver-test/0")
    page.wait_for_timeout(3000)
    page.get_by_text("Fernbedienung").first.click()
    remote_keys(page, "35_remote_pad_mobile")


def remote_keys(page: Page, name: str) -> None:
    """On a remote card: home menu, two times down (shows item 3); then hold down."""
    card = page.locator("pioneer-remote-card")
    card.get_by_role("button", exact=True, name="Schließen").wait_for(timeout=15000)
    card.get_by_role("button", exact=True, name="Schließen").click()
    page.wait_for_timeout(1000)
    card.get_by_role("button", exact=True, name="Menü").click()
    page.wait_for_timeout(1000)
    card.get_by_role("button", exact=True, name="Runter").click()
    card.get_by_role("button", exact=True, name="Runter").click()
    card.get_by_text("3.Data Mgmt").wait_for(timeout=10000)
    shot(page, name)
    page.evaluate(
        """async () => {
            window.presses = 0;
            const hass = document.querySelector("home-assistant").hass;
            await hass.connection.subscribeEvents((event) => {
                if (event.data.service === "send_command") window.presses++;
            }, "call_service");
        }"""
    )
    box = card.get_by_role("button", exact=True, name="Runter").bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    page.wait_for_timeout(1500)  # held: repeats after 0.4 s
    page.mouse.up()
    page.wait_for_timeout(1500)
    shown = card.evaluate("card => card.shadowRoot.getElementById('display').textContent")
    print("held down for 1.5 s:", page.evaluate("window.presses"), "presses, shows", shown)
    card.get_by_role("button", exact=True, name="Schließen").click()


def sidebar_remote(page: Page) -> None:
    """Show the remote in the sidebar (options), use it on a phone and on a desktop."""
    page.evaluate(
        """async () => {
            const hass = document.querySelector("home-assistant").hass;
            const [entry] = await hass.callWS({type: "config_entries/get", domain: "pioneer_avr"});
            const flow = await hass.callApi("POST", "config/config_entries/options/flow",
                {handler: entry.entry_id});
            await hass.callApi("POST", `config/config_entries/options/flow/${flow.flow_id}`,
                {next_step_id: "remote"});
            await hass.callApi("POST", `config/config_entries/options/flow/${flow.flow_id}`,
                {sidebar_remote: true});
        }"""
    )
    page.set_viewport_size({"width": 1280, "height": 900})
    page.goto(f"{URL}/pioneer-vsx-921")
    page.wait_for_timeout(3000)
    shot(page, "36_sidebar_remote")
    page.set_viewport_size({"width": 412, "height": 915})
    page.goto(f"{URL}/pioneer-vsx-921")
    page.wait_for_timeout(3000)
    remote_keys(page, "37_sidebar_remote_mobile")


def remote_standby(page: Page) -> None:
    """Show the sidebar remote in dark mode, in standby (keys disabled) and switched on."""
    page.emulate_media(color_scheme="dark")
    page.set_viewport_size({"width": 412, "height": 915})
    page.evaluate(
        """() => document.querySelector("home-assistant").hass.callService(
            "media_player", "turn_off", {entity_id: "media_player.pioneer_vsx_921"})"""
    )
    page.goto(f"{URL}/pioneer-vsx-921")
    page.wait_for_timeout(4000)
    disabled = (
        page.locator("pioneer-remote-card")
        .get_by_role("button")
        .evaluate_all("buttons => buttons.filter((b) => b.disabled).length")
    )
    print("keys disabled in standby:", disabled)
    shot(page, "40_sidebar_remote_standby_dark")
    page.locator("pioneer-remote-card").get_by_role("button", name="Ein/Aus").click()
    page.wait_for_timeout(4000)
    shot(page, "41_sidebar_remote_on_dark")
    page.emulate_media(color_scheme="light")


def remote_options(page: Page) -> None:
    """Screenshot the options step of the remote (German UI)."""
    page.set_viewport_size({"width": 1280, "height": 900})
    page.goto(f"{URL}/config/integrations/integration/pioneer_avr")
    page.wait_for_timeout(2000)
    page.mouse.click(1159, 330)  # "Configure" cog of the entry (1280x900 layout)
    page.get_by_text("Fernbedienung in der Seitenleiste").click()
    page.wait_for_timeout(2000)
    shot(page, "38_options_remote_de")
    page.keyboard.press("Escape")


def card_picker(page: Page) -> None:
    """Search the card picker of a dashboard for the remote card (German UI)."""
    page.set_viewport_size({"width": 1280, "height": 900})
    page.goto(f"{URL}/receiver-test/0?edit=1")
    page.wait_for_timeout(3000)
    page.get_by_role("button", name=re.compile("Karte hinzufügen|Add card")).first.click()
    page.wait_for_timeout(2000)
    page.get_by_role("tab", name=re.compile("Nach Karte|By card")).click()
    page.wait_for_timeout(1000)
    page.get_by_placeholder(re.compile("Karten durchsuchen|Search cards")).fill("Pioneer")
    page.wait_for_timeout(3000)
    shot(page, "39_card_picker_de")
    page.keyboard.press("Escape")


def device_de(page: Page) -> None:
    """Screenshot the German device page."""
    device_page_de(page)
    shot(page, "27_device_page_de")


def mobile(page: Page) -> None:
    """Screenshot the example dashboard at phone size."""
    page.set_viewport_size({"width": 412, "height": 915})
    page.goto(f"{URL}/receiver-test/0")
    page.wait_for_timeout(4000)
    shot(page, "34_dashboard_mobile")


def device_page_de(page: Page) -> None:
    """Open the device page in the German UI."""
    page.set_viewport_size({"width": 1280, "height": 1600})
    page.goto(f"{URL}/config/integrations/integration/pioneer_avr")
    page.get_by_text(re.compile(r"\d Ger(ä|ae)te?")).first.click()
    page.wait_for_timeout(2000)
    if "/config/devices/dashboard" in page.url:
        page.get_by_text("Pioneer VSX-921", exact=True).first.click()  # 2 devices: a list
    page.get_by_text("Steuerelemente").or_(page.get_by_text("Steuerung")).first.wait_for(
        timeout=30000
    )


def main() -> None:
    """Run the requested steps."""
    SHOTS.mkdir(exist_ok=True)
    steps = {
        "setup": setup,
        "views": views,
        "power_on": power_on,
        "select_source": select_source,
        "slider_max": slider_max,
        "after_panel": after_panel,
        "options": options,
        "standby_error": standby_error,
        "options_apply": options_apply,
        "entities": entities,
        "options_names": options_names,
        "dashboard": dashboard,
        "german": german,
        "listening_modes": listening_modes,
        "zone2": zone2,
        "now_playing": now_playing,
        "mobile": mobile,
        "device_de": device_de,
        "remote_pad": remote_pad,
        "sidebar_remote": sidebar_remote,
        "remote_options": remote_options,
        "remote_standby": remote_standby,
        "card_picker": card_picker,
    }
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        try:
            login(page)
            for name in sys.argv[1:] or ["setup", "views"]:
                steps[name](page)
        except Exception:
            page.screenshot(path=SHOTS / "error.png")
            print("failed at", page.url)
            raise
        finally:
            browser.close()


if __name__ == "__main__":
    main()
