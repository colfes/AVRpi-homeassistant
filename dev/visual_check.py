"""Click through the test instance's UI and take screenshots.

Run inside the Playwright image with host networking (see
dev/test-instance.sh up first):

    docker run --rm --network host -v "$PWD:/work" -w /work \
      mcr.microsoft.com/playwright/python:v1.65.2-noble python dev/visual_check.py <step>

Steps: setup (add the integration via its config flow), views (screenshots of
device page, dashboard and more-info dialogs). Screenshots go to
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
    page.get_by_role("textbox", name="Username").fill(CREDS["HA_USER"])
    page.get_by_role("textbox", name="Password").fill(CREDS["HA_PASSWORD"])
    page.get_by_role("button", name="Log in").click()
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
    page.get_by_text("1 device").first.click()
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
