# Notes for AI assistants

Read [CONTRIBUTING.md](CONTRIBUTING.md) first: layout, architecture, test commands, simulator.

Rules for this repo:
- **Volume safety is the top priority.** Never add a code path that sends a volume above the configured ceiling (of any zone) or uses the relative `VU`/`ZU` commands. All volume writes (main zone and zone 2) go through `PioneerZone.set_volume_raw`. The invariants are listed in CONTRIBUTING.md and covered by tests; keep them passing.
- Protocol work belongs to aiopioneer (pinned in `manifest.json` and `requirements_test.txt`, keep both equal). Don't re-implement the protocol here; extend `receiver.py`.
- **Tests:**
  - Run `dev/run-tests.sh` (ruff + pytest in a Python 3.14 container) before committing.
  - New behaviour gets a test against `tools/pioneer_simulator.py`.
  - Extend the simulator rather than mocking aiopioneer.
  - The remote card/sidebar page (`frontend/pioneer-remote.js`) has no JS unit tests: check changes with `dev/visual_check.py` (steps `remote_pad sidebar_remote remote_standby card_picker`). It changes the volume only through `media_player.volume_up`/`volume_down`, so the ceiling applies; keep it that way.
- **Translations:** user-facing text goes in `strings.json`, then copy it to `translations/en.json` and update `translations/de.json`.
- **Test instance:** use `dev/test-instance.sh` (localhost only, random password) and run `down` when done.
- **GitHub:** only push to this repository. Ask the owner before anything upstream (issues or PRs on aiopioneer or ha-pioneer_async).
