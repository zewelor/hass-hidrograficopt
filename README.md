# Instituto Hidrográfico Integration

Custom Home Assistant integration for Portuguese tide data from Instituto Hidrográfico HMAPI.

## Disclaimer

- This is an unofficial, community-maintained integration.
- It is not affiliated with, endorsed by, or supported by Instituto Hidrográfico.
- Tide data is fetched from public HMAPI endpoints and may change, be delayed, or be temporarily unavailable.
- Do not use this integration as the sole source for navigation safety or other safety-critical decisions.

## Features

- Config flow setup (no YAML required)
- One tide station per config entry
- Service `hidrograficopt.reload_data` for manual refresh

## Installation and setup

You need Home Assistant 2026.6 or later, HACS, and internet access from Home Assistant to `www.hidrografico.pt`.

1. In HACS, open **Custom repositories** from the menu.
2. Add `https://github.com/zewelor/hass-hidrograficopt` as an integration.
3. Download **Instituto Hidrográfico Integration**, then restart Home Assistant.
4. Go to **Settings → Devices & services → Add integration** and select **Instituto Hidrográfico Integration**.
5. In **Station**, select the port whose predictions you want. The list shows each port's name and numeric station ID.
6. Repeat for any additional stations.

Each entry stays linked to its original station. Add another station using **Add integration**.
Its sensors start their own history. Keep the original entry if you want to continue collecting its history.

## Sensors

| Sensor                | Value                                                                                                                             |
| --------------------- | --------------------------------------------------------------------------------------------------------------------------------- |
| Next high tide time   | Timestamp of the next predicted high tide                                                                                         |
| Next high tide height | Predicted height in meters at that high tide                                                                                      |
| Next low tide time    | Timestamp of the next predicted low tide                                                                                          |
| Next low tide height  | Predicted height in meters at that low tide                                                                                       |
| Tide status           | `rising` before a predicted high tide, `falling` before a predicted low tide, or `unknown` when no future prediction is available |

Both height sensors predict future tides. After you upgrade, Home Assistant stops collecting new long-term
statistics for these sensors. The upgrade leaves existing statistics intact. Regular state history continues
under your Recorder settings with the same entity IDs. Heights default to meters, even on systems using
US customary units. You can choose a different unit in each height sensor’s settings.
If you already have long-term statistics, Home Assistant may report that a height sensor
“no longer has a state class”. This is expected for a forecast. You can leave the old statistics in place.
The warning may persist, and charts based only on long-term statistics stop at the upgrade.

The tide status icon points up for a rising tide and down for a falling tide. Waves indicate an unknown direction.
If you set a custom icon, it takes precedence. Home Assistant now displays the default icons for all five sensors
without exposing them in the `icon` state attribute. Use the tide status sensor’s state in templates to check the direction.

The tide status sensor also exposes the returned predictions as a `tides` attribute. Each item has `time`, `height`, and `type`.
The timestamp includes its UTC offset. Heights are in meters and types are `high` or `low`.

## Data updates

Home Assistant requests up to seven days of predictions at setup. By default, it refreshes new stations hourly.
The integration no longer offers an interval setting. Existing stations keep their saved interval of 5–360 whole minutes.
If the saved option is invalid, the integration uses 60 minutes and leaves the station and its history in place.

For a custom schedule, disable polling for the station in Home Assistant's system options.
Create an automation that calls `homeassistant.update_entity` on one of the station's sensors at the times you choose.
At a predicted high or low tide, the sensors switch to the next event using the downloaded forecast. This does not trigger a network request.

## Time handling

HMAPI tide predictions are published in Fuso 0 (UTC), without an explicit
offset in the response. The integration interprets these timestamps as UTC and
returns timezone-aware timestamp sensors. Home Assistant converts them to the
timezone selected by the frontend or user profile.

For example, an HMAPI prediction of `2026-07-12 18:18:00` is `18:18 UTC` and
is displayed as `19:18` in Madeira during WEST (UTC+1).

## Known limitations

- The service may omit forecasts for some stations or provide them late. A reachable service without a future prediction leaves the corresponding sensor unknown.
- If all returned predictions are malformed, the sensors become unavailable until a valid refresh. A valid response with only moon phases leaves tide values unknown.

## Manual refresh

`hidrograficopt.reload_data` refreshes all loaded stations. It takes no fields or targets. In **Developer tools → Actions**, select **Reload tide data**.

```yaml
action: hidrograficopt.reload_data
```

If you request a response, the action returns `status: ok` and `results` keyed by config entry ID.
Each result contains `status`, `entry_id`, `timestamp`, `duration_ms`, and `last_update_success`.
Targets and extra fields are rejected before any station is refreshed.
A refresh failure or the absence of a loaded station produces an action error.

## Use cases and automation example

Display the next high and low tides on a dashboard when planning a beach visit.
To receive a notice at the predicted low tide, add this automation and replace the example sensor with yours.

```yaml
alias: Notify at predicted low tide
triggers:
  - trigger: time
    at: sensor.funchal_next_low_tide_time
actions:
  - action: persistent_notification.create
    data:
      title: Predicted low tide
      message: The published Funchal forecast indicates low tide now.
```

To display the next high tide when the water starts rising, trigger on the direction changing. Replace both example entity IDs with yours.

```yaml
alias: Show the next high tide
triggers:
  - trigger: state
    entity_id: sensor.funchal_tide_status
    from: falling
    to: rising
conditions:
  - condition: template
    value_template: "{{ has_value('sensor.funchal_next_high_tide_time') }}"
actions:
  - action: persistent_notification.create
    data:
      title: The tide is rising
      message: >-
        Next predicted high tide at
        {{ as_local(as_datetime(states('sensor.funchal_next_high_tide_time'))).strftime('%H:%M') }}.
```

## Data source

- HMAPI base: `https://www.hidrografico.pt/hmapi`
- Internal API notes: `docs/development/HMAPI.md`
- Repository icon (`icon.png`) is prepared from the official IH logo asset.

## Breaking change notice

This repository was migrated from a template/demo integration to a real tide integration.
For an invalid saved station, open **Settings → System → Repairs**. If you need its history, restore a backup before removing any entry.
Template entries with no valid station need to be removed and set up again.

### 1.0.0 breaking changes

- Removed template-only internal modules and compatibility wrappers
- Config flow no longer falls back to manual port ID entry when station list cannot be fetched
- `hidrograficopt.reload_data` now raises Home Assistant exceptions on failure instead of returning error payloads
