# Configuration

> Unofficial integration notice: do not rely on this integration as the only data source for safety-critical navigation decisions.

## Initial setup fields

**Station** selects a tide prediction port by name and numeric station ID. To track another port, use **Settings → Devices & services → Add integration** to create a separate station entry. Each port has its own sensors and history.

Home Assistant polls new stations every 60 minutes by default. The integration no longer offers an interval setting.
Existing stations keep their saved interval of 5–360 whole minutes. Invalid values fall back to 60 minutes without changing the saved entry.

For a custom schedule, disable polling in the station's system options and use an automation to call `homeassistant.update_entity` on one of its sensors.

## Tide times

HMAPI publishes tide predictions in Fuso 0 (UTC). Home Assistant stores the
timestamp in UTC and renders it using the timezone selected in the frontend or
user profile. Raw values shown in Developer Tools therefore remain in UTC.

## Service

### `hidrograficopt.reload_data`

Force refresh of tide data for every configured station.

```yaml
service: hidrograficopt.reload_data
```
