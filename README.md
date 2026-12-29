# STB București for Home Assistant

Shows how many minutes are left until the next STB bus, tram or trolleybus reaches the stops you choose.
The arrivals are live, from the public feed of the Bucharest transport authority (TPBI). No account or key is needed.

<!-- ha-marketplace:exclude-start -->
## Install

[![Open this repository in the Marketplace of your Home Assistant.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=ManciuStefan&repository=ha-stb-bucharest&category=integration)

Use the button above, or add `https://github.com/ManciuStefan/ha-stb-bucharest` to the Marketplace (formerly HACS) as a custom repository of type "Integration". Install **STB București**, then restart Home Assistant.

To install it by hand instead, copy `custom_components/stb_bucuresti` into the `custom_components` folder of your Home Assistant configuration, then restart. Create that folder if it does not exist.
<!-- ha-marketplace:exclude-end -->

## Set up

1. Go to **Settings > Devices & services > Add integration** and choose **STB București**.
2. On the integration's page, choose **Add stop**.
3. Pick the stop. The ones nearest to your home come first, and you can search by name, street or line.
   Each side of the street is its own stop, so check the destinations.
4. Tick the lines you want. The stop is named after its direction, such as "Eroii Revolutiei → Progresul", unless you type a name of your own.

To change the lines or the name later, use **Change stop** in the stop's menu.

## Sensors

Each line at each stop gets one sensor. Its value is the number of minutes until the next arrival, and `0` means the vehicle is arriving now.

| Attribute | Meaning |
| --- | --- |
| `line` | The line number |
| `destination` | Where the next vehicle is going |
| `arrival` | The predicted time of the next arrival |
| `next_arrivals` | Up to five arrivals, each with `minutes`, `destination` and `arrival` |

- **Unknown** means no vehicle of that line is on its way. The feed only looks about 45 minutes ahead.
- **Unavailable** means the feed cannot be reached or has stopped updating.
- Vehicles that end their trip at your stop are not shown.
- The metro is not included, because it has no live arrivals.

## Dashboard

### Departure board

![Departure boards for two stops, in the light theme](https://raw.githubusercontent.com/ManciuStefan/ha-stb-bucharest/main/images/departure-board-light.png)

![The same departure boards in the dark theme](https://raw.githubusercontent.com/ManciuStefan/ha-stb-bucharest/main/images/departure-board-dark.png)

The integration comes with its own card, so there is nothing else to install.
Edit a dashboard, choose **Add card**, search for **STB departures** and pick a stop.
The card shows the next vehicles of all the lines you follow at that stop, and it follows along when you change them.
Vehicles due within five minutes are highlighted. Tap a row to open its sensor.

If the card is missing from the list right after an install or update, reload the page in your browser.

In YAML:

```yaml
type: custom:stb-departures-card
device: 0123456789abcdef0123456789abcdef # The stop. The card editor fills this in.
title: Acasă # Optional. The stop's name is used by default.
rows: 4
show_time: true
```

### One line

A plain tile works too. Sensor names depend on the stop's name and on your Home Assistant language, so replace this one with your own:

```yaml
type: tile
entity: sensor.acasa_tram_7
state_content:
  - state
  - destination
```

## Tests

The tests need Python 3.14.

```bash
pip install pytest-homeassistant-custom-component gtfs-realtime-bindings
pytest
```

## License

[MIT](LICENSE). This is a community project, not affiliated with STB or TPBI.
