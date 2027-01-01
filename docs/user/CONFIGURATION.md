# Configuration

**Station** selects a tide prediction port by name and numeric station ID. To track another port, use **Settings → Devices & services → Add integration** to create a separate station entry. Each port has its own sensors and history.

Home Assistant polls new stations every 60 minutes by default. The integration no longer offers an interval setting.
Existing stations keep their saved interval of 5–360 whole minutes. Invalid values fall back to 60 minutes without changing the saved entry.

For a custom schedule, disable polling in the station's system options and use an automation to call `homeassistant.update_entity` on one of its sensors.
Use the [manual refresh action](../../README.md#manual-refresh) to fetch predictions on demand.

HMAPI publishes tide predictions in Fuso 0 (UTC). Home Assistant stores timestamps in UTC and displays them in the time zone selected in your profile.
