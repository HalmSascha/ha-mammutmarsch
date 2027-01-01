/**
 * mammutmarsch-ticket-card - check-in QR code of the next booked march.
 *
 * Shows the QR code of the next own ticket. A tap opens it full screen on a
 * white background. On the day of the event the ticket stays until midnight,
 * then the next one follows. Several tickets for the same day are all shown.
 *
 * The code contains the same text as the one on the ticket PDF,
 * "ticket/<ticket id>". It is drawn in the browser, nothing is sent anywhere.
 *
 * Plain custom element, no build step and no external dependencies.
 *
 *   type: custom:mammutmarsch-ticket-card
 *   entry_id: ...        # optional, only with several Mammutmarsch entries
 */

const TEXT = {
  de: {
    description: "QR-Code des nächsten gebuchten Marschs",
    noGroup: "Startgruppe noch nicht gewählt",
    hint: "Antippen zum Vorzeigen",
    show: "Ticket vorzeigen",
    qr: "QR-Code des Tickets",
    ticket: "Ticket",
    close: "Schließen",
    none: "Kein gebuchter Marsch.",
    noLogin: "Für das Ticket in der Integration mit dem Mammutmarsch-Konto anmelden.",
    unavailable: "Tickets sind gerade nicht abrufbar.",
    loading: "Lade Ticket …",
    error: "Mammutmarsch-Daten nicht verfügbar",
    time: (v) => `${v} Uhr`,
  },
  en: {
    description: "QR code of the next booked march",
    noGroup: "no starting group chosen yet",
    hint: "Tap to show it",
    show: "Show ticket",
    qr: "QR code of the ticket",
    ticket: "Ticket",
    close: "Close",
    none: "No booked march.",
    noLogin: "Sign in with your Mammutmarsch account in the integration to see your ticket.",
    unavailable: "Tickets are not available at the moment.",
    loading: "Loading ticket …",
    error: "Mammutmarsch data not available",
    time: (v) => v,
  },
};

const REFRESH_MS = 10 * 60 * 1000;

function isGerman(hass) {
  return (hass?.locale?.language || hass?.language || "en").toLowerCase().startsWith("de");
}

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[c]);
}

// Tickets of the next day with a booked march. today: YYYY-MM-DD
export function nextTickets(tickets, today) {
  const upcoming = (tickets || []).filter((t) => t.date >= today);
  const first = upcoming.map((t) => t.date).sort()[0];
  return upcoming.filter((t) => t.date === first);
}

// --- QR encoder: byte mode, error correction M, versions 1 to 3 (one block each, up to 42 characters) ---
const VERSIONS = [null, { data: 16, ecc: 10 }, { data: 28, ecc: 16, align: 18 }, { data: 44, ecc: 26, align: 22 }];
const MASKS = [
  (r, c) => (r + c) % 2 === 0, (r) => r % 2 === 0, (r, c) => c % 3 === 0, (r, c) => (r + c) % 3 === 0,
  (r, c) => (Math.floor(r / 2) + Math.floor(c / 3)) % 2 === 0, (r, c) => ((r * c) % 2) + ((r * c) % 3) === 0,
  (r, c) => (((r * c) % 2) + ((r * c) % 3)) % 2 === 0, (r, c) => (((r + c) % 2) + ((r * c) % 3)) % 2 === 0,
];

function gfMul(a, b) {
  let p = 0;
  for (; b; b >>= 1) {
    if (b & 1) p ^= a;
    a = (a << 1) ^ (a & 0x80 ? 0x11d : 0);
  }
  return p;
}

function reedSolomon(data, n) {
  let gen = [1];
  for (let i = 0, root = 1; i < n; i++, root = gfMul(root, 2)) {
    const next = new Array(gen.length + 1).fill(0);
    gen.forEach((g, j) => { next[j] ^= g; next[j + 1] ^= gfMul(g, root); });
    gen = next;
  }
  const rem = [...data, ...new Array(n).fill(0)];
  for (let i = 0; i < data.length; i++) {
    const f = rem[i];
    if (f) gen.forEach((g, j) => { rem[i + j] ^= gfMul(g, f); });
  }
  return rem.slice(data.length);
}

function penalty(m) {
  const n = m.length;
  const lines = [...m, ...m.map((_, c) => m.map((row) => row[c]))];
  let score = 0;
  for (const line of lines) {
    const s = line.join("");
    for (const run of s.match(/0{5,}|1{5,}/g) || []) score += run.length - 2;
    for (let i = 0; i + 11 <= n; i++) {
      const part = s.slice(i, i + 11);
      if (part === "10111010000" || part === "00001011101") score += 40;
    }
  }
  for (let r = 1; r < n; r++) for (let c = 1; c < n; c++) {
    if (m[r][c] === m[r - 1][c] && m[r][c] === m[r][c - 1] && m[r][c] === m[r - 1][c - 1]) score += 3;
  }
  const dark = m.flat().reduce((a, b) => a + b, 0);
  return score + Math.floor(Math.abs((dark * 20) / (n * n) - 10)) * 10;
}

export function qrMatrix(text) {
  const bytes = [...new TextEncoder().encode(text)];
  const version = [1, 2, 3].find((v) => bytes.length <= VERSIONS[v].data - 2);
  if (!version) throw new Error("Text too long for the QR code");
  const { data: size, ecc, align } = VERSIONS[version];
  let bits = "0100" + [bytes.length, ...bytes].map((b) => b.toString(2).padStart(8, "0")).join("") + "0000";
  const words = bits.match(/.{8}/g).map((b) => parseInt(b, 2));
  for (let pad = 0xec; words.length < size; pad ^= 0xec ^ 0x11) words.push(pad);
  bits = [...words, ...reedSolomon(words, ecc)].map((b) => b.toString(2).padStart(8, "0")).join("");

  const n = 17 + 4 * version;
  const base = Array.from({ length: n }, () => new Array(n).fill(null));
  const square = (r0, c0, radius, dark) => {
    for (let r = r0 - radius; r <= r0 + radius; r++) for (let c = c0 - radius; c <= c0 + radius; c++) {
      if (r >= 0 && c >= 0 && r < n && c < n) base[r][c] = dark(Math.max(Math.abs(r - r0), Math.abs(c - c0))) ? 1 : 0;
    }
  };
  for (const [r, c] of [[3, 3], [3, n - 4], [n - 4, 3]]) square(r, c, 4, (d) => d !== 2 && d !== 4);
  if (align) square(align, align, 2, (d) => d !== 1);
  for (let i = 8; i < n - 8; i++) base[6][i] = base[i][6] = i % 2 ? 0 : 1;
  // Format information: bit i is stored in two places.
  const formatCells = (i) => [
    i < 6 ? [i, 8] : i < 8 ? [i + 1, 8] : i === 8 ? [8, 7] : [8, 14 - i],
    i < 8 ? [8, n - 1 - i] : [n - 15 + i, 8],
  ];
  const withFormat = (m, mask) => {
    let rem = mask; // level M has the indicator 00
    for (let i = 0; i < 10; i++) rem = (rem << 1) ^ ((rem >> 9) * 0x537);
    const fmt = ((mask << 10) | rem) ^ 0x5412;
    for (let i = 0; i < 15; i++) for (const [r, c] of formatCells(i)) m[r][c] = (fmt >> i) & 1;
    m[n - 8][8] = 1;
    return m;
  };
  withFormat(base, 0);

  const cells = [];
  for (let right = n - 1, up = true; right > 0; right -= 2, up = !up) {
    if (right === 6) right = 5;
    for (let i = 0; i < n; i++) for (const c of [right, right - 1]) {
      const r = up ? n - 1 - i : i;
      if (base[r][c] === null) cells.push([r, c]);
    }
  }
  let best = null;
  MASKS.forEach((fn, mask) => {
    const m = base.map((row) => [...row]);
    cells.forEach(([r, c], i) => { m[r][c] = (bits[i] === "1" ? 1 : 0) ^ (fn(r, c) ? 1 : 0); });
    withFormat(m, mask);
    const score = penalty(m);
    if (!best || score < best.score) best = { m, score };
  });
  return best.m;
}

function qrSvg(text, label) {
  const m = qrMatrix(text);
  const size = m.length + 8; // quiet zone: 4 modules on each side
  const path = m.flatMap((row, r) => row.map((v, c) => (v ? `M${c + 4} ${r + 4}h1v1h-1z` : ""))).join("");
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${size} ${size}" shape-rendering="crispEdges" role="img" aria-label="${esc(label)}"><path fill="#fff" d="M0 0h${size}v${size}H0z"/><path fill="#000" d="${path}"/></svg>`;
}

const STYLE = `
  button.card { all: unset; box-sizing: border-box; display: flex; gap: 16px; align-items: center; width: 100%; padding: 12px; cursor: pointer; border-radius: inherit; }
  button.card:focus-visible { outline: 2px solid var(--primary-color); outline-offset: -2px; }
  .card .qr { flex: none; width: 132px; border-radius: 8px; overflow: hidden; }
  svg { display: block; width: 100%; height: auto; }
  .text { min-width: 0; line-height: 1.45; }
  .name { font-size: 1.1em; font-weight: 500; }
  .warn { color: var(--warning-color, #ff9800); }
  .hint, .msg { color: var(--secondary-text-color); }
  .hint { font-size: 0.85em; margin-top: 4px; }
  .msg { padding: 16px; }
  dialog { box-sizing: border-box; width: 100vw; height: 100vh; height: 100dvh; max-width: none; max-height: none; margin: 0; border: 0; padding: 16px; background: #fff; color: #000; color-scheme: light; }
  dialog[open] { display: flex; flex-direction: column; align-items: center; justify-content: safe center; gap: 12px; text-align: center; }
  dialog .qr { flex: none; width: min(92vw, 62vh); }
  dialog .name { font-size: 1.5em; }
  dialog .line { font-size: 1.15em; }
  dialog .info { line-height: 1.5; }
  dialog .warn { color: #a04a00; }
  dialog button { font: inherit; color: #000; background: #eee; border: 1px solid #767676; border-radius: 8px; min-height: 44px; padding: 8px 28px; margin-top: 8px; cursor: pointer; }
  @media (orientation: landscape) and (max-height: 600px) {
    dialog[open] { flex-direction: row; gap: 24px; }
    dialog .qr { width: min(50vw, calc(100vh - 32px)); }
  }
`;

export class MammutmarschTicketCard extends HTMLElement {
  static getStubConfig() {
    return {};
  }

  setConfig(config) {
    this._config = config || {};
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    // Reload when a Mammutmarsch sensor changes (coordinator update).
    const stamp = Object.keys(hass.states)
      .filter((id) => id.startsWith("sensor.") && id.includes("mammutmarsch"))
      .map((id) => hass.states[id].last_updated)
      .join("|");
    if (stamp === this._stamp) return;
    this._stamp = stamp;
    this._load();
  }

  connectedCallback() {
    this._timer = setInterval(() => this._load(), REFRESH_MS);
    this._onVisible = () => {
      if (document.visibilityState !== "visible") return;
      this._load();
      if (this.shadowRoot?.querySelector("dialog[open]")) this._keepAwake();
    };
    document.addEventListener("visibilitychange", this._onVisible);
  }

  disconnectedCallback() {
    clearInterval(this._timer);
    document.removeEventListener("visibilitychange", this._onVisible);
    this._letSleep();
  }

  getCardSize() {
    return 3;
  }

  getGridOptions() {
    return { columns: "full", rows: "auto" };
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
      this._error = err?.message || String(err); // a ticket already loaded stays
    } finally {
      this._loading = false;
      this._render();
    }
  }

  _tickets() {
    const d = new Date();
    const today = [d.getFullYear(), d.getMonth() + 1, d.getDate()].map((x) => String(x).padStart(2, "0")).join("-");
    return nextTickets(this._data?.tickets, today);
  }

  _message(t) {
    if (!this._data) return this._error ? `${t.error}: ${this._error}` : t.loading;
    if (!this._data.has_login) return t.noLogin;
    return this._data.errors?.tickets ? t.unavailable : t.none;
  }

  _ticketHtml(ticket, t, locale) {
    const [y, m, d] = ticket.date.split("-").map(Number);
    const date = new Date(y, m - 1, d).toLocaleDateString(locale, {
      weekday: "short", day: "2-digit", month: "2-digit", year: "numeric",
    });
    const group = ticket.starting_group
      ? esc([ticket.starting_group, ticket.start_time && t.time(ticket.start_time)].filter(Boolean).join(", "))
      : `<span class="warn">${t.noGroup}</span>`;
    const qr = `<div class="qr">${qrSvg(`ticket/${ticket.id}`, t.qr)}</div>`;
    const lines = `
      <div class="name">${esc(ticket.name)}</div>
      <div class="line">${esc([date, ticket.distance_label].filter(Boolean).join(" · "))}</div>
      <div class="line">${group}</div>`;
    return `
      <button class="card" type="button" aria-haspopup="dialog">${qr}
        <div class="text">${lines}<div class="hint">${t.hint}</div></div>
      </button>
      <dialog aria-label="${t.show}">${qr}
        <div class="info">${lines}
          <div class="line">${t.ticket} ${esc(ticket.id)}</div>
          <button type="button">${t.close}</button>
        </div>
      </dialog>`;
  }

  _render() {
    if (!this.shadowRoot) return;
    const german = isGerman(this._hass);
    const t = TEXT[german ? "de" : "en"];
    const tickets = this._tickets();
    const message = tickets.length ? "" : this._message(t);
    // Without this check every refresh would close the full screen view.
    const signature = JSON.stringify([german, tickets, message]);
    if (signature === this._signature) return;
    this._signature = signature;

    this.shadowRoot.innerHTML = `<style>${STYLE}</style><ha-card>${
      tickets.length
        ? tickets.map((ticket) => this._ticketHtml(ticket, t, german ? "de-DE" : "en-GB")).join("")
        : `<div class="msg">${esc(message)}</div>`
    }</ha-card>`;
    for (const dialog of this.shadowRoot.querySelectorAll("dialog")) {
      dialog.previousElementSibling.addEventListener("click", () => {
        dialog.showModal();
        this._keepAwake();
      });
      dialog.querySelector("button").addEventListener("click", () => dialog.close());
      dialog.addEventListener("close", () => this._letSleep());
    }
  }

  // Only works over HTTPS and where the browser allows it.
  async _keepAwake() {
    try {
      this._lock = await navigator.wakeLock?.request("screen");
    } catch {
      this._lock = null;
    }
  }

  _letSleep() {
    this._lock?.release().catch(() => {});
    this._lock = null;
  }
}

if (!customElements.get("mammutmarsch-ticket-card")) {
  customElements.define("mammutmarsch-ticket-card", MammutmarschTicketCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "mammutmarsch-ticket-card",
    name: "Mammutmarsch Ticket",
    description: TEXT[(navigator.language || "en").startsWith("de") ? "de" : "en"].description,
    documentationURL: "https://github.com/HalmSascha/ha-mammutmarsch",
  });
}
