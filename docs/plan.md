# v1 plan

Source of truth for v1. Supersedes the design parts of [the handoff](./fire-station-kiosk-handoff.md), which stays as background. Vocabulary: [GLOSSARY.md](../GLOSSARY.md).

## Decisions

| Topic | Decision |
|---|---|
| Platform | balenaCloud, one fleet. Deploy with `balena push <fleet>` from a laptop, no CI. |
| Board | Develop on the existing Pi 4. Production: Pi 5 4 GB, official 27 W PSU, active cooler, A2 SD card (32 GB or more), micro-HDMI → HDMI cable. |
| Network | Wi-Fi. Check the signal at the mounting spot. |
| Browser | `balenasolutions/browser` **v3.0.4** + `display` **0.3.2** blocks, pinned (Wayland). Pulled through a `Dockerfile.template` with `%%BALENA_MACHINE_NAME%%`, so the same compose file works on the Pi 4 and the Pi 5. Remote debugging (CDP) off. |
| Browser API (:5011) | Not mapped in compose, so it is reachable only from other containers (`http://browser:5011`). |
| Display control | **HDMI-CEC** from the Pi with `cec-ctl`: standby / image-view-on, plus a power-status query to re-assert the desired state. MDC over Wi-Fi only if the QM32C ignores CEC. |
| HDMI hotplug | Only if the day-one CEC test shows the browser breaking after standby: append `video=HDMI-A-1:1920x1080@60D` to `/mnt/boot/cmdline.txt` on the host OS (one-time manual edit; it is not a balena variable). |
| Motion | PIR relay contact → optocoupler module → GPIO17. Internal pull-up, active-low, 200 ms software debounce. gpiozero (works on both Pi 4 and Pi 5). |
| Alarm | Subscribe to the monitor's SSE stream `GET https://app.groupalarm.com/api/v1/monitor/sse?view_token=<token>`. An alarm is active while `activeAlarmsData.activeAlarms` in a `data`/`update_data` event is non-empty. Reconnect with backoff. An event without `activeAlarmsData` keeps the previous state (updates may be partial). Log every alarm-state change with the event name and the payload's top-level keys (no personal data), so the first real alarm confirms the format. Undocumented endpoint: if it changes, motion still wakes the display. Verified on 2026-12-10 with the real token: no cookie or auth needed, and the events seen were `status`, `configuration`, `data` (`activeAlarms: null`) and `gong`. Alarm-active payload not yet observed (no test alarm possible). |
| Awake rule | Awake while an alarm is active, or within one idle timeout of the later of: the last motion, or the end of the last alarm. |
| Fail open | The display is woken at controller start and on any unhandled exception. balena restarts a crashed service. Nothing further. |
| Refresh | Nightly at `NIGHTLY_REFRESH_AT` (Europe/Berlin) through the browser block API. Skipped while an alarm is active. |
| Heartbeat | healthchecks.io ping every `HEARTBEAT_INTERVAL_S` with a short status line (awake, last motion age, alarm, stream connected). If the alarm stream returns 404 (view token rotated or revoked), ping `/fail`. |
| Display settings | A one-time checklist in the README, no code. |

## Configuration (balena variables)

| Variable | Service | Default / example |
|---|---|---|
| `LAUNCH_URL` | fleet (all services) | monitor URL with view token (**secret**). The controller reads the view token from it, so there is a single place to change. |
| `KIOSK` | browser | `1`, set in `docker-compose.yml` |
| `EXTRA_FLAGS` | browser | `--force-device-scale-factor=1.25`, tuned on site (`DISPLAY_SCALE` on the display block takes integers only) |
| `CEC_DEVICE` | controller | `/dev/cec0` |
| `PIR_GPIO` | controller | `17` |
| `IDLE_TIMEOUT_S` | controller | `600` |
| `NIGHTLY_REFRESH_AT` | controller | `03:30` |
| `HEALTHCHECK_URL` | controller | healthchecks.io ping URL (**secret**) |
| `HEARTBEAT_INTERVAL_S` | controller | `60` |
| `TZ` | controller | `Europe/Berlin` |

## Repo layout

```
docker-compose.yml        # browser + display blocks (pinned) + controller
browser/Dockerfile.template
controller/Dockerfile
controller/controller.py  # PIR, CEC, alarm stream, nightly refresh, heartbeat
README.md                 # for the station
GLOSSARY.md
docs/
```

`controller.py` includes an assert-based self-check of the awake rule.

## README contents (for the station)

- What the kiosk is and how it behaves.
- Who has balena access: the owner plus one more member (**name TBD before go-live**).
- How to change the monitor URL / view token: two variables, `LAUNCH_URL` and `GA_VIEW_TOKEN`.
- Display menu checklist: Anynet+ (CEC) on, auto source switching off, "No Signal Power Off" off, input set to the Pi's HDMI port, the display's own sleep timers off.
- PIR settings: light threshold at maximum, hold time at minimum, mounted so people walk across its field.
- Wiring: 12 V+ → PIR contact → opto IN+, opto IN− → 12 V−. Opto VCC → Pi 3.3 V, GND → Pi GND, OUT → GPIO17.

## Shopping list (beyond the display and the PIR)

- 12 V DC plug-in power supply, ~1 A
- Optocoupler input module, 1 channel, 12 V in, output that works at 3.3 V (e.g. PC817 module)
- 4-core alarm cable (e.g. J-Y(St)Y 2×2×0.6), jumper wires, WAGO clamps
- Pi 5 kit as listed above

## Day-one tests, in this order

1. ~~`curl -N` the SSE stream with the real token from a laptop, while the monitor page is open in a browser.~~ Stream confirmed working (2026-12-10). A long run showed steady `status` keep-alives, so the second subscriber stayed connected.
2. CEC standby / wake on the QM32C, 20 cycles. The browser must still be showing the page afterwards.
3. Opto output polarity (active-low?).
4. Wi-Fi signal at the mounting spot.
5. `DISPLAY_SCALE` for readability from where people stand.

## Deferred (v2, only if needed)

MDC; a network watcher or an hourly refresh while the display is asleep; a staleness check; the PIR silence alert; CDP.

## Accepted risks

- A dead Pi or a dead PIR goes unnoticed until someone sees it. Judged rare enough. A dead Pi still stops the heartbeat.
- The alarm stream is undocumented and can change without notice.
