/**
 * mammutmarsch-card - Lovelace card for the Mammutmarsch integration.
 *
 * Lists the events from mammutmarsch.de like a season table: image, date,
 * name, start/finish location, distances, start windows, and - with a login -
 * the own ticket (distance, starting group) and past finish times.
 *
 * The data comes from the websocket command "mammutmarsch/data", because the
 * event list is too large for entity attributes.
 *
 * Plain custom element, no build step and no external dependencies.
 *
 *   type: custom:mammutmarsch-card
 *   filter: all          # all | registered | bookable
 *   show_images: true
 *   show_results: true
 *   max_items: 0         # 0 = no limit
 *   year: 2027           # optional
 *   compact: false       # one short entry per event, for small tiles
 */

const TEXT = {
  de: {
    title: "Mammutmarsch",
    registered: "Angemeldet",
    noGroup: "Startgruppe noch nicht gewählt",
    bookable: "Buchbar",
    from: "ab",
    soldOut: "Verkauf geschlossen",
    start: "Start",
    unknown: "noch nicht bekannt",
    windows: "Startfenster",
    incomplete: "unvollständig",
    results: "Ergebnisse",
    noResult: "kein Ergebnis",
    empty: "Keine Events für diesen Filter.",
    loading: "Lade Mammutmarsch-Daten …",
    error: "Mammutmarsch-Daten nicht verfügbar",
    updated: "Stand",
    night_march: "Nachtmammut",
    special_format: "Sonderformat",
    f_title: "Titel",
    f_filter: "Filter",
    f_all: "Alle Events",
    f_registered: "Nur angemeldete",
    f_bookable: "Nur buchbare",
    f_images: "Bilder anzeigen",
    f_results: "Ergebnisse anzeigen",
    f_max: "Maximale Anzahl (0 = alle)",
    f_year: "Nur Jahr (leer = alle)",
    f_compact: "Kompakt (für kleine Kacheln)",
  },
  en: {
    title: "Mammutmarsch",
    registered: "Registered",
    noGroup: "no starting group chosen yet",
    bookable: "Bookable",
    from: "from",
    soldOut: "Sales closed",
    start: "Start",
    unknown: "not announced yet",
    windows: "start windows",
    incomplete: "incomplete",
    results: "Results",
    noResult: "no result",
    empty: "No events for this filter.",
    loading: "Loading Mammutmarsch data …",
    error: "Mammutmarsch data not available",
    updated: "Updated",
    night_march: "Night march",
    special_format: "Special format",
    f_title: "Title",
    f_filter: "Filter",
    f_all: "All events",
    f_registered: "Registered only",
    f_bookable: "Bookable only",
    f_images: "Show images",
    f_results: "Show results",
    f_max: "Maximum number (0 = all)",
    f_year: "Only year (empty = all)",
    f_compact: "Compact (for small tiles)",
  },
};

const REFRESH_MS = 10 * 60 * 1000;

function lang(hass) {
  const l = (hass && (hass.locale?.language || hass.language)) || "en";
  return l.toLowerCase().startsWith("de") ? "de" : "en";
}

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[c]);
}

function safeUrl(url) {
  return typeof url === "string" && /^https:\/\//.test(url) ? url : null;
}

class MammutmarschCard extends HTMLElement {
  static getConfigForm() {
    return {
      schema: [
        { name: "title", selector: { text: {} } },
        {
          name: "filter",
          selector: {
            select: {
              mode: "dropdown",
              options: [
                { value: "all", label: "all" },
                { value: "registered", label: "registered" },
                { value: "bookable", label: "bookable" },
              ],
            },
          },
        },
        { name: "show_images", selector: { boolean: {} } },
        { name: "show_results", selector: { boolean: {} } },
        { name: "max_items", selector: { number: { min: 0, max: 100, mode: "box" } } },
        { name: "year", selector: { number: { min: 2024, max: 2035, mode: "box" } } },
        { name: "compact", selector: { boolean: {} } },
      ],
      computeLabel: (schema, hass) => {
        const t = TEXT[lang(hass)];
        return {
          title: t.f_title, filter: t.f_filter, show_images: t.f_images,
          show_results: t.f_results, max_items: t.f_max, year: t.f_year,
          compact: t.f_compact,
        }[schema.name];
      },
    };
  }

  static getStubConfig() {
    return { filter: "all", show_images: true, show_results: true, max_items: 0 };
  }

  setConfig(config) {
    this._config = { filter: "all", show_images: true, show_results: true, max_items: 0, ...config };
    if (!["all", "registered", "bookable"].includes(this._config.filter)) {
      throw new Error("mammutmarsch-card: filter must be all, registered or bookable");
    }
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    this._render();
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    const stamp = this._stateStamp(hass);
    if (first || stamp !== this._lastStamp) {
      this._lastStamp = stamp;
      this._load();
    }
  }

  connectedCallback() {
    this._timer = setInterval(() => this._load(), REFRESH_MS);
  }

  disconnectedCallback() {
    clearInterval(this._timer);
  }

  getCardSize() {
    return 3 + Math.min(this._data?.events?.length || 3, 10);
  }

  // Reload when a Mammutmarsch sensor changes (coordinator update).
  _stateStamp(hass) {
    return Object.keys(hass.states)
      .filter((id) => id.startsWith("sensor.") && id.includes("mammutmarsch"))
      .map((id) => hass.states[id].last_updated)
      .join("|");
  }

  async _load() {
    if (!this._hass || this._loading) return;
    this._loading = true;
    try {
      const msg = { type: "mammutmarsch/data" };
      if (this._config?.entry_id) msg.entry_id = this._config.entry_id;
      this._data = await this._hass.callWS(msg);
      this._error = null;
    } catch (err) {
      this._error = err?.message || String(err);
    } finally {
      this._loading = false;
      this._render();
    }
  }

  _fmtDate(iso, withYear = true) {
    const [y, m, d] = iso.split("-").map(Number);
    const date = new Date(y, m - 1, d);
    return date.toLocaleDateString(lang(this._hass) === "de" ? "de-DE" : "en-GB", {
      weekday: "short", day: "2-digit", month: "2-digit", ...(withYear ? { year: "numeric" } : {}),
    });
  }

  _fmtPrice(value, currency) {
    if (value == null) return "";
    return new Intl.NumberFormat(lang(this._hass) === "de" ? "de-DE" : "en-GB", {
      style: "currency", currency: currency || "EUR",
    }).format(value);
  }

  _events() {
    const c = this._config;
    const now = new Date();
    const today = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
    let list = (this._data?.events || []).filter((e) => e.date >= today);
    if (c.filter === "registered") list = list.filter((e) => e.ticket);
    if (c.filter === "bookable") list = list.filter((e) => e.bookable);
    if (c.year) list = list.filter((e) => e.date.startsWith(String(c.year)));
    if (c.max_items > 0) list = list.slice(0, c.max_items);
    return list;
  }

  _eventRow(e, t) {
    const c = this._config;
    const img = c.show_images && safeUrl(e.image)
      ? `<img class="img" src="${esc(e.image)}" alt="${esc(e.name)}" loading="lazy">`
      : "";
    const type = t[e.event_type] ? `<span class="tag">${esc(t[e.event_type])}</span>` : "";
    // Booked start time of the own ticket wins; the event's public start
    // windows are only shown when there is no booked time (or as extra info).
    let windows = e.start_times ? esc(e.start_times) : "";
    if (windows && !e.start_times_complete) windows += ` <span class="muted">(${t.incomplete})</span>`;
    let start;
    if (e.ticket?.start_time) {
      start = `<b>${esc(e.ticket.start_time)}</b>`;
      if (e.ticket.starting_group) start += ` (${esc(e.ticket.starting_group)})`;
      if (windows) start += ` <span class="muted">· ${t.windows}: ${windows}</span>`;
    } else {
      start = windows || `<span class="muted">${t.unknown}</span>`;
    }

    let badge = "";
    if (e.ticket) {
      const group = e.ticket.starting_group
        ? `${esc(e.ticket.starting_group)}${e.ticket.start_time ? `, ${esc(e.ticket.start_time)}` : ""}`
        : `<span class="warn">${t.noGroup}</span>`;
      badge = `<div class="badge ok">✔ ${t.registered}: ${esc(e.ticket.distance_label || "")} · ${group}</div>`;
    } else if (e.bookable) {
      const price = e.price_from != null ? ` ${t.from} ${this._fmtPrice(e.price_from, e.currency)}` : "";
      badge = `<div class="badge">${t.bookable}${price}</div>`;
    } else if (e.sales_closed) {
      badge = `<div class="badge muted">${t.soldOut}</div>`;
    }

    const url = safeUrl(e.url);
    const name = url
      ? `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(e.name)}</a>`
      : esc(e.name);

    if (c.compact) {
      return `
      <div class="row compact ${e.ticket ? "mine" : ""}">
        <div class="body">
          <div class="name"><span class="date">${this._fmtDate(e.date, false)}</span> ${name} <span class="dist">${esc(e.distances_label)}</span></div>
          ${badge}
        </div>
      </div>`;
    }

    return `
      <div class="row ${e.ticket ? "mine" : ""}">
        ${img}
        <div class="body">
          <div class="date">${this._fmtDate(e.date)} ${type}</div>
          <div class="name">${name} <span class="dist">${esc(e.distances_label)}</span></div>
          <div class="line">📍 ${esc(e.location)}</div>
          <div class="line">⏱ ${t.start}: ${start}</div>
          ${badge}
        </div>
      </div>`;
  }

  _results(t) {
    const results = this._data?.results || [];
    if (!this._config.show_results || !results.length) return "";
    const rows = results.map((r) => `
      <tr>
        <td>${this._fmtDate(r.date)}</td>
        <td>${esc(r.name)}</td>
        <td>${esc(r.distance_label || "")}</td>
        <td class="time">${r.finish_time ? `${esc(r.finish_time)} h` : `<span class="muted">${t.noResult}</span>`}</td>
      </tr>`).join("");
    return `<h3>${t.results}</h3><table>${rows}</table>`;
  }

  _render() {
    if (!this.shadowRoot || !this._config) return;
    const t = TEXT[lang(this._hass)];
    let content;
    if (this._error) {
      content = `<div class="muted">${t.error}: ${esc(this._error)}</div>`;
    } else if (!this._data) {
      content = `<div class="muted">${t.loading}</div>`;
    } else {
      const events = this._events();
      content = events.length
        ? events.map((e) => this._eventRow(e, t)).join("")
        : `<div class="muted">${t.empty}</div>`;
      content += this._results(t);
      if (this._config.compact) return this._paint(t, content);
      const upd = new Date(this._data.updated).toLocaleString(lang(this._hass) === "de" ? "de-DE" : "en-GB");
      content += `<div class="footer">${t.updated}: ${esc(upd)}</div>`;
    }
    this._paint(t, content);
  }

  _paint(t, content) {
    this.shadowRoot.innerHTML = `
      <style>
        ha-card { padding: 12px 16px 8px; }
        .header { font-size: 1.3em; font-weight: 500; margin-bottom: 8px; }
        .row { display: flex; gap: 12px; padding: 10px 0; border-top: 1px solid var(--divider-color); }
        .row:first-of-type { border-top: none; }
        .row.mine { border-left: 4px solid var(--success-color, #4caf50); padding-left: 8px; }
        .img { width: 112px; height: 112px; object-fit: contain; border-radius: 8px; flex: none; }
        .body { flex: 1; min-width: 0; }
        .date { color: var(--secondary-text-color); font-size: 0.9em; }
        .name { font-weight: 500; font-size: 1.05em; }
        .name a { color: var(--primary-text-color); text-decoration: none; }
        .name a:hover { text-decoration: underline; }
        .dist { color: var(--secondary-text-color); font-weight: 400; }
        .line { font-size: 0.9em; overflow-wrap: anywhere; }
        .tag { background: var(--secondary-background-color); border-radius: 6px; padding: 0 6px; font-size: 0.85em; }
        .badge { display: inline-block; margin-top: 4px; padding: 2px 8px; border-radius: 10px; font-size: 0.85em;
                 background: var(--secondary-background-color); }
        .badge.ok { background: rgba(76, 175, 80, 0.18); }
        .warn { color: var(--warning-color, #ff9800); }
        .muted { color: var(--secondary-text-color); }
        h3 { margin: 16px 0 4px; font-weight: 500; }
        table { width: 100%; border-collapse: collapse; font-size: 0.9em; }
        td { padding: 3px 4px; border-top: 1px solid var(--divider-color); }
        td.time { text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }
        .footer { margin-top: 8px; font-size: 0.8em; color: var(--secondary-text-color); text-align: right; }
        .row.compact { padding: 6px 0; }
        .row.compact .name { font-size: 0.95em; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
        .row.compact .badge { margin-top: 2px; padding: 0 8px; }
        ha-card.compact { padding: 8px 16px 4px; height: 100%; box-sizing: border-box; overflow: hidden; }
        ha-card.compact .header { font-size: 1.1em; margin-bottom: 2px; }
        @media (max-width: 450px) { .img { width: 80px; height: 80px; } }
      </style>
      <ha-card class="${this._config.compact ? "compact" : ""}">
        <div class="header">${esc(this._config.title || t.title)}</div>
        ${content}
      </ha-card>`;
  }
}

if (!customElements.get("mammutmarsch-card")) {
  customElements.define("mammutmarsch-card", MammutmarschCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "mammutmarsch-card",
    name: "Mammutmarsch",
    description: "Mammutmarsch events, own registrations and finish times",
    documentationURL: "https://github.com/HalmSascha/ha-mammutmarsch",
  });
}
