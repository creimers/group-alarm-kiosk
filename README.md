# Alarm monitor kiosk

The screen on the wall shows our GroupAlarm monitor. It is asleep most of the time and wakes up when:

- someone walks in (motion sensor), or
- an alarm is active.

It goes back to sleep 10 minutes after the last motion or after the alarm ends. A Raspberry Pi behind the screen runs everything; it is managed remotely through **balenaCloud**.

## Who to ask

balena access (can change settings, see logs, push updates):

- Christoph Reimers (owner)
- **TBD — add a second person before go-live**

Heartbeat emails (healthchecks.io) go to the same people.

## Common tasks

**Change the monitor URL / view token** (e.g. after GroupAlarm rotates it): balenaCloud → fleet → *Variables* → edit `LAUNCH_URL`. It applies to all services; the controller reads the view token from it. The device restarts the services within a minute.

**Screen too small / too big:** fleet variable `EXTRA_FLAGS` = `--force-device-scale-factor=1.25` (try 1.1–1.5) on the `browser` service. `DISPLAY_SCALE` on the `display` service only takes whole numbers (1 or 2).

**See what's happening:** balenaCloud → device → *Logs*. The controller logs every wake/sleep, alarm start/end, and refresh.

**Deploy a code change:** `balena push <fleet-name>` from this repo.

## Configuration (balena variables)

| Variable | Scope | Default | |
|---|---|---|---|
| `LAUNCH_URL` | fleet (all services) | — | `https://app.groupalarm.com/de/monitor/<id>?view_token=<token>&theme=dark-theme`. **Secret.** |
| `HEALTHCHECK_URL` | controller | — | healthchecks.io ping URL. **Secret.** Leave unset to disable the heartbeat. |
| `IDLE_TIMEOUT_S` | controller | `600` | Seconds the screen stays awake after the last motion / end of alarm. |
| `NIGHTLY_REFRESH_AT` | controller | `03:30` | Daily page reload (Europe/Berlin), skipped during an alarm. |
| `HEARTBEAT_INTERVAL_S` | controller | `60` | Set the healthchecks.io period to match, grace ~5 min. |
| `PIR_GPIO` | controller | `17` | |
| `CEC_DEVICE` | controller | `/dev/cec0` | Try `/dev/cec1` if the screen doesn't react and the HDMI cable is in the other port. |

## Setup from scratch

1. balenaCloud: create a fleet (device type *Raspberry Pi 4 (64-bit)* or *Raspberry Pi 5*), add a device with Wi-Fi credentials, flash the SD card with balenaEtcher, boot the Pi.
2. Set `LAUNCH_URL` (fleet variable) and `HEALTHCHECK_URL`.
3. `balena push <fleet-name>`.
4. Connect the Pi to the screen with the HDMI port next to the USB-C power socket (HDMI0).

### Screen settings (once, in the Samsung menu)

- Anynet+ (HDMI-CEC): **on**
- Automatic source switching: **off**
- Source: the HDMI input the Pi is plugged into
- "No Signal Power Off" / auto power off: **off**
- The screen's own sleep / eco timers: **off**

### Motion sensor (Bauhaus "Ana", 12–24 V)

On the sensor: light threshold at **maximum** (otherwise it only works in the dark), hold time at **minimum** (10 s). Mount it so people walk *across* its field of view.

Wiring (the sensor's relay contact never touches the Pi directly):

```
12 V PSU +  ──► sensor power +            12 V PSU −  ──► sensor power −
12 V PSU +  ──► sensor contact ──► opto IN+      opto IN−  ──► 12 V PSU −
Pi 3.3 V (pin 1) ──► opto VCC     Pi GND (pin 6) ──► opto GND     opto OUT ──► GPIO17 (pin 11)
```

The controller expects the opto output to go **low** on motion. If the screen wakes when nobody is there and sleeps when someone is, the module is the other way round: tell whoever maintains the code.

## Troubleshooting

**Screen doesn't sleep or wake:** check the logs for `cec command failed`. Check Anynet+ is on; try `CEC_DEVICE=/dev/cec1`.

**Screen wakes, but shows nothing / the browser is gone after sleeping:** the screen drops its HDMI connection in standby. Force the Pi to keep it: in the balenaCloud device's *Terminal*, open a shell on the **host OS** and append ` video=HDMI-A-1:1920x1080@60D` to the single line in `/mnt/boot/cmdline.txt`, then reboot. (Use `HDMI-A-2` if the cable is in HDMI1.)

**Screen dark during an alarm:** switch it on with the remote. If it shows "no signal", unplug the Pi's power and plug it back in.

**Heartbeat email "down":** the Pi is offline (power, Wi-Fi) or the controller keeps crashing (see logs). A *fail* (rather than *down*) means GroupAlarm rejected the view token: update `LAUNCH_URL`.

## How it works

`docker-compose.yml` runs three services: `display` (Wayland compositor) and `browser` (Chromium, kiosk mode), both pinned balena blocks, plus `controller/controller.py`, which reads the motion sensor, listens to the GroupAlarm monitor's event stream for active alarms, switches the screen over HDMI-CEC, reloads the page nightly, and pings healthchecks.io. Design and decisions: [docs/plan.md](docs/plan.md). Terms: [GLOSSARY.md](GLOSSARY.md).

## Tide widget (`tide/`)

A static page showing the Este tide state (Hochwasser / Niedrigwasser / auflaufend / ablaufend, from live PEGELONLINE gauge data fetched in the browser every 5 min), the estimated next high and low water, and a bar showing where the level sits between low and high water. Hochwasser / Niedrigwasser = the top / bottom 15 % of the last 30 h range. Embed it in the GroupAlarm monitor as an iframe. It can be hosted anywhere static, e.g. GitHub Pages.

- Gauge: `?station=BUXTEHUDE` (default). Others on the Este: `ESTE INNERES SPERRWERK BP`, `ESTE INNERES SPERRWERK AP`.
- The next high/low water is the last measured one plus one mean tidal period (12 h 25 min). It doesn't account for wind or storm surge, hence the "ca.".
- Test locally: `cd tide && python3 -m http.server`, then open http://localhost:8000. Self-check: `node tide/extremes.test.mjs`.
