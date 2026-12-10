# Fire station alarm monitor kiosk: handoff for a coding session

## Goal

A wall display at our fire station that shows the **GroupAlarm monitor** page (`https://app.groupalarm.com/de/monitor/<id>?view_token=<token>`).

- The screen is off about 95% of the time. It wakes when someone **walks in** (PIR sensor) or when an **alarm is active** (detected from the page).
- Runs unattended 24/7. Remote updates and remote config through **balenaCloud**.
- Lean: as little custom code as possible, no custom web UI.

Reference, not a template: [Chris78B/ga-kiosk](https://github.com/Chris78B/ga-kiosk), an Ubuntu/Openbox/Chromium kiosk with a Flask config UI, watchdogs and auto-update for Feuerwehr Hove. balena covers most of what it builds by hand. Don't copy its architecture.

## Hardware

| Part | Notes |
|---|---|
| **Samsung QM32C** (32", 1920×1080, rated 24/7, Tizen 7) | Signage display. Controlled over **MDC** (TCP port 1515 or RS-232). About 55 W typical, 0.5 W in sleep. Has 3× HDMI and RJ-45. |
| **Raspberry Pi 5** (Pi 4 with 4 GB is acceptable) | balenaOS. Use Ethernet if the station has it. Optional PoE HAT. Good SD card or USB SSD. |
| **PIR detector, low-voltage, potential-free contact**, e.g. "Ana" 12–24 V AC/DC, 180°, 12 m (Bauhaus) | Datasheet lists a 2 W minimum load (it's a relay contact). **Don't wire it straight to the GPIO.** |
| **Optocoupler input module** (12 V in → 3.3 V out) | The PIR contact switches 12 V into the optocoupler (about 10 mA, which keeps the relay contact clean). The optocoupler output goes to a GPIO. Also isolates the long cable run. |
| 12 V power supply | Powers the PIR and the optocoupler input side. |

PIR settings on the device itself:
- **Light threshold at maximum / always on.** Otherwise it only triggers in the dark.
- **Hold time at minimum (10 s).** The real timeout lives in software.
- Mount it so people walk *across* its field of view, not straight toward it.

## Architecture (one balena fleet, `docker-compose.yml`)

```
┌──────────────── Raspberry Pi (balenaOS) ────────────────┐
│                                                          │
│  browser  (balena browser block, Chromium, X11)          │
│    LAUNCH_URL = GroupAlarm monitor URL incl. view_token  │
│    KIOSK=1                                               │
│    API :5011 (refresh, url, ping)                        │
│    Chrome remote debugging port (default 35173)          │
│          ▲  refresh / DOM check                          │
│          │                                               │
│  controller  (Python, single service)                    │
│    - reads PIR via GPIO (libgpiod / gpiozero+lgpio)      │
│    - checks for an active alarm via CDP                  │
│    - controls the display over MDC (python-samsung-mdc)  │
│    - scheduled + recovery page refresh                   │
│    - heartbeat to healthchecks.io                        │
│          │ MDC TCP :1515                                 │
└──────────┼───────────────────────────────────────────────┘
           ▼
     Samsung QM32C (HDMI input from the Pi)
```

There are two services: the `browser` block, pinned to a specific image version, and our own `controller`.

## Controller behaviour

### Display state machine
```
display_on  =  (now - last_motion < IDLE_TIMEOUT)  OR  alarm_active  OR  controller_degraded
```
- On a rising edge, send an MDC command to turn on. On a falling edge, send one to turn off.
- **Check whether to use panel or power.** `python-samsung-mdc` has both a `panel` command (backlight/panel off, electronics stay running, wake should be fast) and `power`. Measure wake time and reliability for each and pick one.
- Re-assert the desired state every N minutes. The display can be switched by hand with its remote control, and it can lose power.
- **Fail open.** If the PIR, the CDP check or the controller itself is broken (exceptions, a stuck GPIO, CDP unreachable for some time), keep the screen **on** and report the problem in the heartbeat.

### PIR
- Input from the optocoupler module, debounced in software (around 100–200 ms).
- Record `last_motion` and report it in the heartbeat.
- Raise an alert if there's been no motion for `PIR_SILENCE_ALERT_DAYS` (default 7). This catches a dead sensor.

### Alarm detection (needs research)
- First choice: check whether **GroupAlarm has an API or webhook** for active alarms that works with a monitor/view token. (Not checked yet.)
- Fallback: connect to Chromium's remote debugging port through **CDP**, `Runtime.evaluate` on a stable DOM marker that is only present while an alarm is shown. The selector or JS expression comes from an env var so it can be changed without a redeploy.
- Polling interval about 2–5 s.

### Keeping the page fresh
The biggest real risk is a page that looks fine but has stopped updating (WebSocket dropped, session expired). Nobody notices while the screen is off.
- Nightly refresh through the browser block API (`/refresh` on :5011).
- Refresh when the network comes back (detect connectivity changes).
- Optional staleness check through CDP, e.g. look for a clock or timestamp on the page that should change. Refresh if it doesn't.

### Heartbeat
- Ping a healthchecks.io URL every `HEARTBEAT_INTERVAL`, with a payload: display state, last motion age, alarm_active, last refresh, CDP reachable, MDC reachable, degraded flags.
- Missing pings mean the Pi is offline or the controller is dead, and healthchecks.io sends an email.

## Configuration (balena fleet/device variables)

| Variable | Service | Example / default |
|---|---|---|
| `LAUNCH_URL` | browser | `https://app.groupalarm.com/de/monitor/<id>?view_token=<token>&theme=dark-theme` (**secret**) |
| `KIOSK` | browser | `1` |
| zoom/scale | browser | check the browser block's README for the exact variable. Tune it for readability from where people actually stand. |
| `MDC_HOST` | controller | display IP (give it a fixed DHCP lease) |
| `MDC_DISPLAY_ID` | controller | `0` or `1` (check in the display's settings) |
| `MDC_MODE` | controller | `panel` \| `power` |
| `PIR_GPIO` | controller | e.g. `17` |
| `IDLE_TIMEOUT_S` | controller | `600` |
| `ALARM_CHECK_JS` | controller | JS expression that returns true while an alarm is shown |
| `ALARM_POLL_S` | controller | `3` |
| `NIGHTLY_REFRESH_AT` | controller | `03:30` (Europe/Berlin) |
| `HEALTHCHECK_URL` | controller | healthchecks.io ping URL (**secret**) |
| `HEARTBEAT_INTERVAL_S` | controller | `60` |
| `PIR_SILENCE_ALERT_DAYS` | controller | `7` |

## Implementation notes

- **GPIO on a Pi 5:** `RPi.GPIO` doesn't work there (RP1 chip). Use `libgpiod` (v2 Python bindings) or `gpiozero` with the `lgpio` backend. The container needs `/dev/gpiochip*`, so map the device or run it privileged.
- **MDC:** the `python-samsung-mdc` library (asyncio, has a CLI too). Newer Samsung signage may require "Secured Protocol" (TLS with a PIN). The library supports it, but check the display's settings. Enable MDC/network control in the display menu. Also turn off automatic source switching and "no signal → standby".
- **CDP:** a plain WebSocket client is enough; no need for Playwright. Get the page's target from `http://localhost:<port>/json`.
- Single-file Python service, asyncio, structured logs to stdout (visible in the balena dashboard).
- Pin the browser block image. It has moved to `balena-io-experimental`, so expect little maintenance. If it causes trouble, replace it with our own minimal Chromium container.

## Things to verify on real hardware

1. Try the QM32C's **built-in web engine / URL launcher** with the monitor URL. If it handles the page well, consider skipping the Pi entirely (but then there's no controller logic). Expected: too slow. Test it anyway, it costs nothing.
2. Wake time and reliability for MDC `panel` vs `power`.
3. Whether the GroupAlarm page has a stable DOM marker for "alarm active". Check whether GroupAlarm offers an API.
4. Whether the GroupAlarm page reconnects by itself after a network drop.
5. Whether the PIR false-triggers from heaters, sunlight through the bay doors, or warm vehicles. (False positives are harmless.)

## Milestones

1. Fleet + browser block showing the monitor URL in kiosk mode.
2. Controller: PIR → MDC on/off with an idle timeout.
3. Heartbeat + nightly and recovery refresh.
4. Alarm detection (API or CDP) wired into the state machine.
5. Fail-open handling, re-asserting the display state, sensor-silence alert.
6. A short README for the station: what it is, who has balena access (add at least one other member to the balena organisation), how to change the URL/token.

## Out of scope

- A local web UI for configuration (balena variables replace it).
- Touch interaction, multiple URLs, rotating pages.
- Audio.
