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
- Sensors for:
  - Next high tide time
  - Next high tide height
  - Next low tide time
  - Next low tide height
  - Tide status (`rising`, `falling`, `unknown`)
- `tide_status` sensor includes `tides` attributes with parsed tide events
- Service `hidrograficopt.reload_data` for manual refresh

## Installation (HACS)

1. Open HACS -> Integrations -> Custom repositories
2. Add `https://github.com/zewelor/hass-hidrograficopt` as `Integration`
3. Install "Instituto Hidrográfico Integration"
4. Restart Home Assistant

## Configuration

1. Go to Settings -> Devices & Services
2. Add integration "Instituto Hidrográfico Integration"
3. Select a tide station

## Options

- Update interval in minutes (default: 60)

Existing entries keep their saved polling interval of 5–360 whole minutes.
If the saved option is invalid, the integration uses 60 minutes and leaves the station and its history in place.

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
