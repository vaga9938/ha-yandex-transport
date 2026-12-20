/* Community transport cards for HA. No external resources. */
const strings = {
  en: { empty: 'No routes to display', noTimes: 'No arrival times', unavailable: 'Unavailable', stale: 'Data is stale',
    updated: 'Updated', predicted: 'Forecast', scheduled: 'Schedule', entity: 'Stop sensor',
    bus: 'Bus', minibus: 'Minibus', trolleybus: 'Trolleybus', tramway: 'Tram' },
  ru: { empty: 'Нет маршрутов для отображения', noTimes: 'Нет времени прибытия', unavailable: 'Нет данных', stale: 'Данные устарели',
    updated: 'Обновлено', predicted: 'Прогноз', scheduled: 'Расписание', entity: 'Сенсор остановки',
    bus: 'Автобус', minibus: 'Маршрутка', trolleybus: 'Троллейбус', tramway: 'Трамвай' },
};

const element = (tag, text, className) => {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (className) node.className = className;
  return node;
};

class TransportCard extends HTMLElement {
  setConfig(config) {
    if (!config.entity) throw new Error('Entity is required');
    this.config = config;
    this.render();
  }

  set hass(hass) {
    this._hass = hass;
    this.render();
  }

  get detailed() { return false; }
  getCardSize() { return 3; }

  static getConfigElement() { return document.createElement('yandex-transport-plus-editor'); }
  static getStubConfig(hass) {
    const entity = Object.keys(hass.states).find(key => Array.isArray(hass.states[key].attributes.routes));
    return { entity: entity || '' };
  }

  render() {
    if (!this.config || !this._hass) return;
    const lang = this._hass.language.startsWith('ru') ? 'ru' : 'en';
    const t = strings[lang];
    const state = this._hass.states[this.config.entity];
    const attrs = state?.attributes || {};
    const card = element('ha-card');
    const scope = ':is(yandex-transport-plus-card, yandex-transport-plus-detailed-card)';
    card.append(element('style', `
      ${scope} .content { padding: 16px; }
      ${scope} h2 { font-size: 1.15rem; margin: 0 0 4px; }
      ${scope} .meta { color: var(--secondary-text-color); font-size: .85rem; }
      ${scope} .row { display: grid; grid-template-columns: minmax(44px, auto) minmax(0, 1fr) minmax(0, 100px);
        align-items: start; gap: 12px; padding: 12px 0; border-top: 1px solid var(--divider-color); }
      ${scope} .number { font-weight: 700; font-size: 1.2rem; overflow-wrap: anywhere; }
      ${scope} .warning { color: var(--warning-color, #b97800); }
      ${scope} .time { text-align: end; overflow-wrap: anywhere; }
      @media (max-width: 350px) { ${scope} .row { gap: 6px; } ${scope} .content { padding: 12px; } }
    `));
    const content = element('div', null, 'content');
    card.append(content);
    content.append(element('h2', this.config.title || attrs.stop_name || state?.attributes.friendly_name || t.entity));
    if (attrs.region) content.append(element('div', attrs.region, 'meta'));
    const format = value => new Intl.DateTimeFormat(lang, { hour: '2-digit', minute: '2-digit',
      timeZone: this._hass.config.time_zone }).format(new Date(value));
    if (!state || state.state === 'unavailable') {
      content.append(element('p', t.unavailable));
    } else {
      if (attrs.stale) content.append(element('p', t.stale, 'warning'));
      if (attrs.last_success) content.append(element('p', `${t.updated} ${format(attrs.last_success)}`, 'meta'));
      let found = false;
      for (const route of attrs.routes || []) {
        const upcoming = (route.arrivals || []).filter(a => Date.parse(a.at) >= Date.now());
        found = true;
        const row = element('div', null, 'row');
        row.append(element('span', route.route, 'number'));
        const direction = element('div');
        direction.append(element('div', route.direction || ''), element('span', t[route.type] || route.type || '', 'meta'));
        row.append(direction);
        const times = element('div', null, 'time');
        if (!upcoming.length) times.append(element('div', t.noTimes, 'meta'));
        for (const arrival of upcoming.slice(0, this.detailed ? 5 : 1)) {
          times.append(element('div', arrival.at.slice(11, 16)), element('div', t[arrival.kind], 'meta'));
        }
        row.append(times);
        content.append(row);
      }
      if (!found) content.append(element('p', t.empty));
    }
    this.replaceChildren(card);
  }
}

class DetailedTransportCard extends TransportCard {
  get detailed() { return true; }
}

class TransportEditor extends HTMLElement {
  setConfig(config) { this.config = config; this.render(); }
  set hass(hass) { this._hass = hass; this.render(); }
  render() {
    if (!this.config || !this._hass) return;
    const t = strings[this._hass.language.startsWith('ru') ? 'ru' : 'en'];
    const select = element('select');
    select.setAttribute('aria-label', t.entity);
    select.append(new Option(t.entity, ''));
    for (const [id, state] of Object.entries(this._hass.states)) {
      if (Array.isArray(state.attributes.routes)) select.append(new Option(state.attributes.friendly_name || id, id));
    }
    select.value = this.config.entity || '';
    select.addEventListener('change', () => {
      this.dispatchEvent(new CustomEvent('config-changed', {
        detail: { config: { ...this.config, entity: select.value } }, bubbles: true, composed: true,
      }));
    });
    this.replaceChildren(select);
  }
}

for (const [name, type] of [
  ['yandex-transport-plus-card', TransportCard],
  ['yandex-transport-plus-detailed-card', DetailedTransportCard],
  ['yandex-transport-plus-editor', TransportEditor],
]) {
  if (!customElements.get(name)) customElements.define(name, type);
}

window.customCards = window.customCards || [];
for (const [type, name] of [
  ['yandex-transport-plus-card', 'Yandex Transport Plus'],
  ['yandex-transport-plus-detailed-card', 'Yandex Transport Plus — Detailed'],
]) {
  if (!window.customCards.some(card => card.type === type)) window.customCards.push({ type, name, preview: true });
}
