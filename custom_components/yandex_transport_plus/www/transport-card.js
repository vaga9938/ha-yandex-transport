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

const isSummary = ({ attributes: a }) => Boolean(a.transport_summary ||
  (a.stop_id && a.stop_name && Array.isArray(a.routes)));

const age = (value, lang) => {
  const seconds = Math.max(0, Math.floor((Date.now() - Date.parse(value)) / 1000));
  const [unit, scale] = seconds < 60 ? ['second', 1] : seconds < 3600 ? ['minute', 60]
    : seconds < 86400 ? ['hour', 3600] : ['day', 86400];
  return new Intl.RelativeTimeFormat(lang).format(-Math.floor(seconds / scale), unit);
};

class TransportCard extends HTMLElement {
  setConfig(config) {
    if (!config.entity) throw new Error('Entity is required');
    this.config = config;
    this.render();
  }

  set hass(hass) {
    const old = this._hass;
    this._hass = hass;
    const id = this.config?.entity;
    if (old && old.language === hass.language && old.config.time_zone === hass.config.time_zone &&
        old.states[id] === hass.states[id] && (!this._stampId ||
          old.states[this._stampId] === hass.states[this._stampId]) &&
        (this._stampId || hass.states[id]?.state !== 'unavailable')) return;
    this.render();
  }

  connectedCallback() { this.render(); }
  disconnectedCallback() { clearTimeout(this._tick); }

  get detailed() { return false; }
  getCardSize() { return 3; }

  static getConfigElement() { return document.createElement('yandex-transport-plus-editor'); }
  static getStubConfig(hass) {
    const entity = Object.keys(hass.states).find(key => isSummary(hass.states[key]));
    return { entity: entity || '' };
  }

  render() {
    clearTimeout(this._tick);
    if (!this.config || !this._hass) return;
    const lang = this._hass.language.startsWith('ru') ? 'ru' : 'en';
    const t = strings[lang];
    const state = this._hass.states[this.config.entity];
    const attrs = state?.attributes || {};
    const states = this._hass.states;
    const expired = Date.parse(attrs.expires_at) <= Date.now();
    const offline = !state || state.state === 'unavailable' || attrs.stale || expired;
    this._stampId = offline && attrs.transport_summary
      ? Object.keys(states).find(id => states[id].attributes.transport_last_update === attrs.transport_summary)
      : undefined;
    const stamp = attrs.source_time || states[this._stampId]?.state || attrs.last_success;
    let next = Infinity;
    const card = element('ha-card');
    const scope = ':is(yandex-transport-plus-card, yandex-transport-plus-detailed-card)';
    card.append(element('style', `
      ${scope} .content { padding: 16px; overflow-wrap: anywhere; }
      ${scope} .row > div { min-width: 0; }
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
    content.append(element('h2', this.config.title || attrs.friendly_name || attrs.stop_name || t.entity));
    if (attrs.region) content.append(element('div', attrs.region, 'meta'));
    const format = value => new Intl.DateTimeFormat(lang, { hour: '2-digit', minute: '2-digit',
      timeZone: this._hass.config.time_zone }).format(new Date(value));
    if (Number.isFinite(Date.parse(stamp))) {
      content.append(element('p', `${t.updated} ${age(stamp, lang)} · ${format(stamp)}`, 'meta'));
      const elapsed = Math.max(0, Date.now() - Date.parse(stamp));
      const step = elapsed < 60000 ? 10000 : 60000;
      next = Date.now() + step - (elapsed % step);
    }
    if (offline) {
      content.append(element('p', attrs.stale || expired ? t.stale : t.unavailable, 'warning'));
    } else {
      if (attrs.expires_at) next = Math.min(next, Date.parse(attrs.expires_at));
      let found = false;
      for (const route of attrs.routes || []) {
        const upcoming = (route.arrivals || []).filter(a => Date.parse(a.at) > Date.now());
        if (upcoming.length) next = Math.min(next, Date.parse(upcoming[0].at));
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
    if (this.isConnected && Number.isFinite(next)) {
      this._tick = setTimeout(() => this.render(), Math.max(20, next - Date.now() + 5));
    }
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
    const options = Object.entries(this._hass.states)
      .filter(([, state]) => isSummary(state))
      .map(([id, state]) => [id, state.attributes.friendly_name || id]);
    const key = JSON.stringify([t.entity, options]);
    if (this._options === key) {
      this.querySelector('select').value = this.config.entity || '';
      return;
    }
    this._options = key;
    const select = element('select');
    select.setAttribute('aria-label', t.entity);
    select.append(new Option(t.entity, ''));
    for (const [id, name] of options) select.append(new Option(name, id));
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
