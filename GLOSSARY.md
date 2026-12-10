# Fire Station Alarm Monitor Kiosk

A wall display in the fire station that shows the GroupAlarm monitor page and is switched on only when someone is present or an alarm is running.

## Language

**Monitor page**:
The GroupAlarm web page for one monitor, opened with its view token, that the kiosk displays full-screen.
_Avoid_: dashboard, alarm page, website

**View token**:
The secret in the monitor page URL that grants read-only access to that one monitor. Anyone holding it can see alarm details.
_Avoid_: API key, token (unqualified)

**Alarm**:
A GroupAlarm call-out that is currently active, i.e. listed among the monitor's active alarms.
_Avoid_: Einsatz, alert, notification

**Motion**:
A trigger from the PIR detector, meaning someone is in the room.
_Avoid_: presence, occupancy

**Idle timeout**:
How long after the last motion the display stays on when there is no alarm.
_Avoid_: hold time (that is the PIR's own setting)

**Awake / asleep**:
Whether the display panel is showing the monitor page or switched off. The Pi and the browser keep running while the display is asleep.
_Avoid_: on/off (ambiguous with mains power), standby

**Fail open**:
The rule that whenever the kiosk can't trust its own state, the display stays awake.
