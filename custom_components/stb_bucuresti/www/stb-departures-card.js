/*
 * Departure board for one STB stop.
 *
 * type: custom:stb-departures-card
 * device: <the stop's device ID, chosen in the card editor>
 * title: <optional; the stop's name when empty>
 * rows: 4
 * show_time: true
 */

const CARD = "stb-departures-card";
const PLATFORM = "stb_bucuresti";
const DEFAULT_ROWS = 4;
const SOON_MINUTES = 5;
const ICONS = {
  bus: "mdi:bus",
  tram: "mdi:tram",
  trolleybus: "mdi:bus-electric",
};

const TEXTS = {
  en: {
    name: "STB departures",
    description: "The next buses, trams and trolleybuses at an STB stop.",
    device: "Stop",
    title: "Title",
    title_help: "Leave empty to use the stop's name.",
    rows: "Number of departures",
    show_time: "Show the arrival time",
    now: "now",
    min: "min",
    choose: "Choose a stop in the card's settings.",
    missing: "This stop is no longer set up.",
    offline: "Live arrivals are not available right now.",
    none: "Nothing in the next 45 minutes.",
  },
  ro: {
    name: "Plecări STB",
    description: "Următoarele autobuze, tramvaie și troleibuze dintr-o stație STB.",
    device: "Stație",
    title: "Titlu",
    title_help: "Lasă gol ca să folosești numele stației.",
    rows: "Număr de plecări",
    show_time: "Arată ora sosirii",
    now: "acum",
    min: "min",
    choose: "Alege o stație din setările cardului.",
    missing: "Stația nu mai este configurată.",
    offline: "Datele live nu sunt disponibile acum.",
    none: "Niciun vehicul în următoarele 45 de minute.",
  },
};

const textsFor = (language) =>
  (language || "").toLowerCase().startsWith("ro") ? TEXTS.ro : TEXTS.en;
// The card list and the editor form are built without access to `hass`.
const pageTexts = () => textsFor(document.documentElement.lang);

const STYLE = `
  ha-card { height: 100%; box-sizing: border-box; padding: 12px 16px; overflow: hidden; }
  .title {
    font-size: 16px; font-weight: 500; line-height: 24px; margin-bottom: 4px;
    color: var(--primary-text-color);
  }
  .row {
    display: grid; align-items: center; column-gap: 12px; min-height: 40px;
    grid-template-columns: 76px minmax(0, 1fr) auto auto;
    color: var(--primary-text-color); cursor: pointer;
  }
  .row + .row { border-top: 1px solid var(--divider-color); }
  .row:focus-visible { outline: 2px solid var(--primary-color); outline-offset: -2px; }
  .line {
    display: flex; align-items: center; justify-content: center; gap: 4px;
    height: 28px; border-radius: 8px; font-weight: 700; --mdc-icon-size: 18px;
    background: color-mix(in srgb, var(--vehicle) 20%, transparent);
  }
  .line ha-icon { color: var(--vehicle); }
  .bus { --vehicle: var(--blue-color, #2196f3); }
  .tram { --vehicle: var(--teal-color, #009688); }
  .trolleybus { --vehicle: var(--purple-color, #926bc7); }
  .destination { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .minutes { padding: 2px 8px; border-radius: 8px; font-weight: 700; white-space: nowrap; }
  .soon { background: color-mix(in srgb, var(--warning-color, #ffa600) 28%, transparent); }
  .now { background: color-mix(in srgb, var(--error-color, #db4437) 28%, transparent); }
  .time { color: var(--secondary-text-color); font-variant-numeric: tabular-nums; }
  .message { color: var(--secondary-text-color); line-height: 40px; }
`;

const element = (tag, className, text) => {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
};

const stopSensors = (hass, device) =>
  Object.values(hass.entities).filter(
    (entity) => entity.platform === PLATFORM && entity.device_id === device
  );

class StbDeparturesCard extends HTMLElement {
  static getConfigForm() {
    const texts = pageTexts();
    return {
      schema: [
        {
          name: "device",
          required: true,
          selector: { device: { integration: PLATFORM } },
        },
        { name: "title", selector: { text: {} } },
        { name: "rows", selector: { number: { min: 1, max: 15, mode: "box" } } },
        { name: "show_time", selector: { boolean: {} } },
      ],
      computeLabel: (field) => texts[field.name],
      computeHelper: (field) => texts[`${field.name}_help`],
    };
  }

  static getStubConfig(hass) {
    const sensor = Object.values(hass.entities).find(
      (entity) => entity.platform === PLATFORM && entity.device_id
    );
    return {
      device: sensor ? sensor.device_id : "",
      rows: DEFAULT_ROWS,
      show_time: true,
    };
  }

  setConfig(config) {
    this._config = { rows: DEFAULT_ROWS, show_time: true, ...config };
    this._inputs = undefined;
    if (this._hass) this._update();
  }

  set hass(hass) {
    this._hass = hass;
    if (this._config) this._update();
  }

  getCardSize() {
    return 1 + Math.ceil((this._config?.rows ?? DEFAULT_ROWS) * 0.8);
  }

  getGridOptions() {
    return { columns: 12, rows: "auto", min_columns: 6 };
  }

  _update() {
    const hass = this._hass;
    const sensors = stopSensors(hass, this._config.device);
    // `hass` changes with every state in the house; draw only for this stop's.
    const inputs = [
      hass.language,
      hass.locale,
      hass.devices[this._config.device],
      ...sensors.flatMap((entity) => [entity, hass.states[entity.entity_id]]),
    ];
    if (
      this._inputs?.length === inputs.length &&
      inputs.every((value, index) => value === this._inputs[index])
    ) {
      return;
    }
    this._inputs = inputs;
    this._draw(sensors);
  }

  _draw(sensors) {
    const texts = textsFor(this._hass.language);
    const device = this._hass.devices[this._config.device];
    const card = element("ha-card");
    const title = this._config.title || device?.name_by_user || device?.name;
    if (title) card.append(element("div", "title", title));

    const states = sensors
      .map((entity) => ({ entity, state: this._hass.states[entity.entity_id] }))
      .filter(({ state }) => state);
    const departures = states
      .flatMap(({ entity, state }) =>
        (state.attributes.next_arrivals || []).map((arrival) => ({
          ...arrival,
          entity,
          line: state.attributes.line,
          at: new Date(arrival.arrival),
        }))
      )
      .sort((a, b) => a.at - b.at)
      .slice(0, this._config.rows || DEFAULT_ROWS);

    if (departures.length) {
      card.append(...departures.map((departure) => this._row(departure, texts)));
    } else {
      let message = texts.none;
      if (!this._config.device) message = texts.choose;
      else if (!device || !states.length) message = texts.missing;
      else if (states.every(({ state }) => state.state === "unavailable"))
        message = texts.offline;
      card.append(element("div", "message", message));
    }

    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    this.shadowRoot.replaceChildren(element("style", "", STYLE), card);
  }

  _row({ entity, line, destination, minutes, at }, texts) {
    const vehicle = ICONS[entity.translation_key] ? entity.translation_key : "bus";
    const row = element("div", "row");
    row.tabIndex = 0;
    row.setAttribute("role", "button");

    const badge = element("div", `line ${vehicle}`);
    const icon = element("ha-icon");
    icon.setAttribute("icon", ICONS[vehicle]);
    badge.append(icon, element("span", "", line));

    const urgency = minutes < 1 ? "now" : minutes <= SOON_MINUTES ? "soon" : "";
    const remaining = minutes < 1 ? texts.now : `${minutes} ${texts.min}`;
    row.append(
      badge,
      element("div", "destination", destination || "–"),
      element("div", `minutes ${urgency}`, remaining)
    );
    if (this._config.show_time) {
      const time = at.toLocaleTimeString("ro-RO", {
        hour: "2-digit",
        minute: "2-digit",
        timeZone: this._hass.config?.time_zone,
      });
      row.append(element("div", "time", time));
    }

    const open = () =>
      this.dispatchEvent(
        new CustomEvent("hass-more-info", {
          detail: { entityId: entity.entity_id },
          bubbles: true,
          composed: true,
        })
      );
    row.addEventListener("click", open);
    row.addEventListener("keydown", (event) => {
      if (event.key !== "Enter" && event.key !== " ") return;
      event.preventDefault();
      open();
    });
    return row;
  }
}

if (!customElements.get(CARD)) {
  customElements.define(CARD, StbDeparturesCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: CARD,
    name: pageTexts().name,
    description: pageTexts().description,
    preview: true,
    documentationURL: "https://github.com/ManciuStefan/ha-stb-bucharest#dashboard",
    // Offered when someone adds one of the stop's sensors to a dashboard.
    getEntitySuggestion: (hass, entityId) => {
      const entity = hass.entities[entityId];
      return entity?.platform === PLATFORM && entity.device_id
        ? { config: { type: `custom:${CARD}`, device: entity.device_id } }
        : null;
    },
  });
}
