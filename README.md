# STB București for Home Assistant

Shows how many minutes are left until the next STB bus, tram or trolleybus reaches the stops you choose.
The arrivals are live, from the public feed of the Bucharest transport authority (TPBI). No account or key is needed.

## Install

In the Marketplace (formerly HACS), add `https://github.com/ManciuStefan/ha-stb-bucharest` as a custom repository of type "Integration". Install **STB București**, then restart Home Assistant.

To install it by hand instead, copy `custom_components/stb_bucuresti` into the `custom_components` folder of your Home Assistant configuration, then restart. Create that folder if it does not exist.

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

Replace the sensor names below with your own. They depend on the stop's name and on your Home Assistant language, for example `sensor.acasa_tramvai_7` in Romanian.

A tile for one line, light enough for a wall display:

```yaml
type: tile
entity: sensor.acasa_tram_7
state_content:
  - state
  - destination
```

A departure board for a whole stop:

```yaml
type: markdown
title: Acasă
content: >
  {% set lines = ['sensor.acasa_tram_7', 'sensor.acasa_bus_381'] %}
  {% set ns = namespace(rows=[]) %}
  {% for id in lines %}
  {% for a in state_attr(id, 'next_arrivals') or [] %}
  {% set ns.rows = ns.rows + [dict(a, line=state_attr(id, 'line'))] %}
  {% endfor %}
  {% endfor %}
  {% for a in (ns.rows | sort(attribute='minutes'))[:6] %}
  **{{ a.line }}** {{ a.destination }}: {{ a.minutes }} min<br>
  {% else %}
  Nimic în următoarele minute
  {% endfor %}
```

## Tests

The tests need Python 3.14.

```bash
pip install pytest-homeassistant-custom-component gtfs-realtime-bindings
pytest
```
