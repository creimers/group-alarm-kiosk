"""Kiosk controller: wakes the display on motion or an active alarm, sleeps it after the idle timeout.

See docs/plan.md for the design and GLOSSARY.md for the vocabulary.
Run `python controller.py --selftest` to check the decision logic without hardware.
"""

import datetime
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request, urlopen

LAUNCH_URL = os.environ.get("LAUNCH_URL", "")
PIR_GPIO = int(os.environ.get("PIR_GPIO", "17"))
IDLE_TIMEOUT_S = float(os.environ.get("IDLE_TIMEOUT_S", "600"))
NIGHTLY_REFRESH_AT = os.environ.get("NIGHTLY_REFRESH_AT", "03:30")
HEALTHCHECK_URL = os.environ.get("HEALTHCHECK_URL", "").rstrip("/")
HEARTBEAT_INTERVAL_S = float(os.environ.get("HEARTBEAT_INTERVAL_S", "60"))
CEC_DEVICE = os.environ.get("CEC_DEVICE", "/dev/cec0")
BROWSER_API = os.environ.get("BROWSER_API", "http://browser:5011")
REASSERT_S = 60

state = SimpleNamespace(
    awake=True,
    last_motion=time.monotonic(),  # counts boot as motion: the display stays awake for one idle timeout after start
    alarm=False,
    alarm_ended=float("-inf"),
    stream_up=False,
    token_invalid=False,
)


def log(msg):
    print(f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S} {msg}", flush=True)


# --- decision logic (pure, covered by selftest) ---------------------------------


def should_be_awake(now, last_motion, alarm, alarm_ended, idle_timeout):
    if alarm:
        return True
    return now - max(last_motion, alarm_ended) < idle_timeout


def alarm_from_payload(payload, previous):
    """Alarm state from a `data`/`update_data` event; updates may be partial, so a missing field keeps `previous`."""
    data = payload.get("activeAlarmsData") if isinstance(payload, dict) else None
    if not isinstance(data, dict) or "activeAlarms" not in data:
        return previous
    return bool(data["activeAlarms"])


def view_token(launch_url):
    return parse_qs(urlsplit(launch_url).query).get("view_token", [""])[0]


def selftest():
    inf = float("-inf")
    assert should_be_awake(100, 0, True, inf, 600)  # alarm wins
    assert should_be_awake(500, 0, False, inf, 600)  # recent motion
    assert not should_be_awake(700, 0, False, inf, 600)  # idle
    assert should_be_awake(700, 0, False, 200, 600)  # within idle timeout after alarm end
    assert not should_be_awake(900, 0, False, 200, 600)
    assert alarm_from_payload({"activeAlarmsData": {"activeAlarms": [{"id": 1}]}}, False) is True
    assert alarm_from_payload({"activeAlarmsData": {"activeAlarms": None}}, True) is False
    assert alarm_from_payload({"activeAlarmsData": {"activeAlarms": []}}, True) is False
    assert alarm_from_payload({"somethingElse": 1}, True) is True  # partial update keeps state
    assert alarm_from_payload([], False) is False
    assert view_token("https://app.groupalarm.com/de/monitor/42?view_token=abc&theme=dark-theme") == "abc"
    assert view_token("") == ""


# --- display (HDMI-CEC) ---------------------------------------------------------


def cec(*args):
    try:
        r = subprocess.run(["cec-ctl", "-d", CEC_DEVICE, *args], capture_output=True, text=True, timeout=10)
        return r.returncode == 0, r.stdout
    except Exception as e:
        log(f"cec-ctl failed: {e}")
        return False, ""


def set_display(awake):
    cec("--playback", "--osd-name", "Kiosk")  # (re)claim a CEC address; it can get lost when the display sleeps
    ok, _ = cec("--to", "0", "--image-view-on" if awake else "--standby")
    log(f"display -> {'awake' if awake else 'asleep'}{'' if ok else ' (cec command failed)'}")


def display_is_on():
    """True/False from the display's own power report, None if unknown or in transition."""
    ok, out = cec("--to", "0", "--give-device-power-status")
    m = re.search(r"pwr-state: (\w+)", out) if ok else None
    return {"on": True, "standby": False}.get(m.group(1)) if m else None


# --- alarm stream (GroupAlarm monitor SSE) --------------------------------------


def alarm_stream(url):
    backoff = 5
    first_data = True
    while True:
        try:
            with urlopen(Request(url, headers={"Accept": "text/event-stream"}), timeout=120) as resp:
                state.stream_up, state.token_invalid, backoff = True, False, 5
                log("alarm stream connected")
                event, data = None, []
                for raw in resp:
                    line = raw.decode("utf-8", "replace").rstrip("\r\n")
                    if line.startswith("event:"):
                        event = line[6:].strip()
                    elif line.startswith("data:"):
                        data.append(line[5:].removeprefix(" "))
                    elif line == "":
                        if event in ("data", "update_data") and data:
                            handle_event(event, "\n".join(data), first_data)
                            first_data = first_data and event != "data"
                        event, data = None, []
        except HTTPError as e:
            state.token_invalid = e.code == 404  # GroupAlarm answers 404 for an unknown view token
            log(f"alarm stream: HTTP {e.code}{' (view token invalid?)' if e.code == 404 else ''}")
        except Exception as e:
            log(f"alarm stream: {type(e).__name__}: {e}")
        state.stream_up = False
        time.sleep(backoff)
        backoff = min(backoff * 2, 300)


def handle_event(event, raw, first_data):
    try:
        payload = json.loads(raw)
    except ValueError:
        log(f"alarm stream: unparseable {event} event")
        return
    keys = sorted(payload) if isinstance(payload, dict) else type(payload).__name__
    if first_data:
        log(f"alarm stream: first {event} event, top-level keys {keys}")  # keys only: payloads carry personal data
    alarm = alarm_from_payload(payload, state.alarm)
    if alarm != state.alarm:
        log(f"alarm {'STARTED' if alarm else 'ended'} ({event}, keys {keys})")
        if not alarm:
            state.alarm_ended = time.monotonic()
        state.alarm = alarm


# --- heartbeat and refresh ------------------------------------------------------


def heartbeat():
    while True:
        age = int(time.monotonic() - state.last_motion)
        body = f"awake={int(state.awake)} motion_age_s={age} alarm={int(state.alarm)} stream_up={int(state.stream_up)} token_invalid={int(state.token_invalid)}"
        try:
            urlopen(HEALTHCHECK_URL + ("/fail" if state.token_invalid else ""), data=body.encode(), timeout=10).close()
        except Exception as e:
            log(f"heartbeat failed: {e}")
        time.sleep(HEARTBEAT_INTERVAL_S)


def refresh_browser():
    try:
        urlopen(Request(f"{BROWSER_API}/refresh", data=b"", method="POST"), timeout=10).close()
        log("browser refreshed")
    except Exception as e:
        log(f"browser refresh failed: {e}")


# --- main loop ------------------------------------------------------------------


def run():
    from gpiozero import Button  # imported here so --selftest runs without GPIO libraries

    pir = Button(PIR_GPIO, pull_up=True)  # optocoupler output pulls the pin low on motion
    token = view_token(LAUNCH_URL)
    if token:
        base = "{0.scheme}://{0.netloc}".format(urlsplit(LAUNCH_URL))
        threading.Thread(target=alarm_stream, args=(f"{base}/api/v1/monitor/sse?view_token={token}",), daemon=True).start()
    else:
        log("no view_token in LAUNCH_URL: alarm detection off")
    if HEALTHCHECK_URL:
        threading.Thread(target=heartbeat, daemon=True).start()

    refresh_hm = tuple(int(x) for x in NIGHTLY_REFRESH_AT.split(":"))
    refreshed_on = None
    last_check = time.monotonic()
    set_display(True)
    log(f"started: PIR GPIO{PIR_GPIO}, idle timeout {IDLE_TIMEOUT_S:.0f}s, nightly refresh {NIGHTLY_REFRESH_AT}")

    while True:
        now = time.monotonic()
        if pir.is_pressed:  # the PIR holds its contact for ≥10 s, so 0.5 s polling cannot miss motion
            state.last_motion = now

        want = should_be_awake(now, state.last_motion, state.alarm, state.alarm_ended, IDLE_TIMEOUT_S)
        if want != state.awake:
            state.awake = want
            set_display(want)
            last_check = now
        elif now - last_check >= REASSERT_S:  # someone may have used the remote, or the display lost power
            last_check = now
            if display_is_on() not in (None, state.awake):
                log("display state drifted, re-asserting")
                set_display(state.awake)

        t = datetime.datetime.now()
        if (t.hour, t.minute) == refresh_hm and refreshed_on != t.date():
            refreshed_on = t.date()
            if state.alarm:
                log("nightly refresh skipped: alarm active")
            else:
                refresh_browser()

        time.sleep(0.5)


def main():
    selftest()
    if "--selftest" in sys.argv:
        print("selftest ok")
        return
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))  # turn balena's stop signal into an exception so `finally` runs
    try:
        run()
    finally:
        set_display(True)  # fail open: crash or stop leaves the display awake; balena restarts the service


if __name__ == "__main__":
    main()
