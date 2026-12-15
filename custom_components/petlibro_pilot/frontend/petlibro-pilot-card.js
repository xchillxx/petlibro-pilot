/* Petlibro Pilot – Dashboard-Karte für den Polar Wet Food Feeder (Healthmirror-Stil). */

const CARD_VERSION = "0.5.5";
const DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"];
const DAY_SHORT = { mon: "Mo", tue: "Di", wed: "Mi", thu: "Do", fri: "Fr", sat: "Sa", sun: "So" };
const TRAY_COLOR = { 1: "#4FDBF5", 2: "#9970FF", 3: "#B2F259" };
const DURATION_PRESETS = [30, 60, 120];
const DIALOG_PRESETS = [5, 15, 30, 60, 120];
const STATUS = {
  geschlossen: { label: "Geschlossen", color: "rgba(255,255,255,.58)" },
  offen: { label: "Offen", color: "#3DED9E" },
  dreht: { label: "Dreht …", color: "#FFCC47" },
  oeffnet: { label: "Öffnet …", color: "#FFCC47" },
  schliesst: { label: "Schließt …", color: "#FF8F42" },
  fehler: { label: "Fehler", color: "#FF546B" },
};

const esc = (v) =>
  String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const hm = (date) => date.toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" });

function dayLabel(date) {
  const now = new Date();
  const d0 = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const d1 = new Date(date.getFullYear(), date.getMonth(), date.getDate());
  const diff = Math.round((d1 - d0) / 86400000);
  if (diff === 0) return "Heute";
  if (diff === 1) return "Morgen";
  if (diff === -1) return "Gestern";
  return date.toLocaleDateString("de-DE", { weekday: "short", day: "2-digit", month: "2-digit" });
}

function countdown(ms) {
  if (ms <= 0) return "0:00";
  const s = Math.round(ms / 1000);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  if (h > 0) return `${h}:${String(m).padStart(2, "0")} h`;
  return `${m}:${String(sec).padStart(2, "0")} min`;
}

function eatText(sec) {
  if (sec == null) return "";
  if (sec < 60) return `${sec} s`;
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return s ? `${m} min ${s} s` : `${m} min`;
}

// Fresszeit heute: Minuten deutsch formatiert („13,6 min“, ab 1 h „1:05 h“)
function minText(min) {
  if (!Number.isFinite(min)) return "–";
  if (min >= 60) return `${Math.floor(min / 60)}:${String(Math.round(min % 60)).padStart(2, "0")} h`;
  return `${min.toLocaleString("de-DE", { maximumFractionDigits: 1 })} min`;
}

// Tagesverlauf der Fresszeit aus dem HA-Verlauf: {"JJJJ-MM-TT": [[Minute des Tages, Wert], …]}.
// Petlibro setzt den Wert erst ein paar Minuten nach Mitternacht zurück → die ersten 6 min weglassen.
function eatDays(entries) {
  const days = {};
  for (const e of entries || []) {
    const v = Number(e.s);
    const sec = e.lc ?? e.lu;
    if (!Number.isFinite(v) || !sec) continue;
    const t = new Date(sec * 1000);
    const mins = t.getHours() * 60 + t.getMinutes();
    if (mins < 6) continue;
    const key = `${t.getFullYear()}-${t.getMonth() + 1}-${t.getDate()}`;
    (days[key] = days[key] || []).push([mins, v]);
  }
  return days;
}

// Vergleich mit den Vortagen zur gleichen Uhrzeit (Ø der letzten bis zu 7 Tage, mind. 3).
function eatCompare(days, now) {
  const tMin = now.getHours() * 60 + now.getMinutes();
  const atT = [];
  const totals = [];
  for (let i = 1; i <= 7; i++) {
    const d = new Date(now.getFullYear(), now.getMonth(), now.getDate() - i);
    const list = days?.[`${d.getFullYear()}-${d.getMonth() + 1}-${d.getDate()}`];
    if (!list || !list.length) continue;
    let v = 0;
    for (const [mins, val] of list) if (mins <= tMin) v = val;
    atT.push(v);
    totals.push(Math.max(...list.map((x) => x[1])));
  }
  if (atT.length < 3) return null;
  const avg = (a) => a.reduce((x, y) => x + y, 0) / a.length;
  return { expected: avg(atT), dayAvg: avg(totals), days: atT.length };
}

// Farbe der Tageszahl: im Soll grün, etwas drunter gelb, deutlich drunter orange/rot.
function eatColor(today, cmp) {
  if (!Number.isFinite(today)) return "var(--sec)";
  if (!cmp || cmp.expected < 1.5) return today > 0 ? "var(--lime)" : "#fff";
  const r = today / cmp.expected;
  if (r >= 0.85) return "var(--lime)";
  if (r >= 0.6) return "var(--yellow)";
  if (r >= 0.4) return "var(--orange)";
  return "var(--red)";
}

function eatShort(sec) {
  if (sec == null) return "";
  if (sec === 0) return "0 min";
  if (sec < 60) return `${sec} s`;
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return s ? `${m}:${String(s).padStart(2, "0")}` : `${m} min`;
}

function sinceText(ms) {
  const min = Math.max(0, Math.floor(ms / 60000));
  if (min < 60) return `${min} min`;
  return `${Math.floor(min / 60)}:${String(min % 60).padStart(2, "0")} h`;
}

function untilText(ms) {
  if (ms <= 0) return "jetzt";
  const min = Math.round(ms / 60000);
  if (min < 60) return `in ${min} min`;
  const h = Math.floor(min / 60);
  const m = min % 60;
  return `in ${h}:${String(m).padStart(2, "0")} h`;
}

function daysText(days) {
  const set = new Set(days);
  if (set.size === 7) return "Täglich";
  if (set.size === 5 && !set.has("sat") && !set.has("sun")) return "Werktags";
  if (set.size === 2 && set.has("sat") && set.has("sun")) return "Wochenende";
  return DAYS.filter((d) => set.has(d)).map((d) => DAY_SHORT[d]).join(", ");
}

function sector(cx, cy, r0, r1, a0, a1) {
  // Ringsegment, Winkel im Uhrzeigersinn ab oben (Grad)
  const p = (r, a) => {
    const rad = ((a - 90) * Math.PI) / 180;
    return [cx + r * Math.cos(rad), cy + r * Math.sin(rad)];
  };
  const large = a1 - a0 > 180 ? 1 : 0;
  const [x0, y0] = p(r1, a0);
  const [x1, y1] = p(r1, a1);
  const [x2, y2] = p(r0, a1);
  const [x3, y3] = p(r0, a0);
  return `M${x0},${y0} A${r1},${r1} 0 ${large} 1 ${x1},${y1} L${x2},${y2} A${r0},${r0} 0 ${large} 0 ${x3},${y3} Z`;
}

function arc(cx, cy, r, a0, a1) {
  // Kreisbogen im Uhrzeigersinn ab oben (Grad)
  const p = (a) => {
    const rad = ((a - 90) * Math.PI) / 180;
    return [cx + r * Math.cos(rad), cy + r * Math.sin(rad)];
  };
  const [x0, y0] = p(a0);
  const [x1, y1] = p(a1);
  return `M${x0},${y0} A${r},${r} 0 ${a1 - a0 > 180 ? 1 : 0} 1 ${x1},${y1}`;
}

function polar(cx, cy, r, a) {
  const rad = ((a - 90) * Math.PI) / 180;
  return [cx + r * Math.cos(rad), cy + r * Math.sin(rad)];
}

const STYLE = `
:host { display:block; --bg1:#0D0F1C; --bg2:#030308; --card:rgba(255,255,255,.055); --stroke:rgba(255,255,255,.09);
  --sec:rgba(255,255,255,.58); --ter:rgba(255,255,255,.35); --green:#3DED9E; --lime:#B2F259; --yellow:#FFCC47;
  --orange:#FF8F42; --red:#FF546B; --blue:#5C99FF; --violet:#9970FF; --cyan:#4FDBF5;
  --num: ui-rounded, "SF Pro Rounded", "SF Compact Rounded", system-ui, -apple-system, "Segoe UI", sans-serif;
  --txt: -apple-system, system-ui, "Segoe UI", Roboto, sans-serif; container-type:inline-size; }
* { box-sizing:border-box; }
.root { position:relative; min-height:calc(100vh - var(--header-height, 56px)); color:#fff; font-family:var(--txt);
  background: radial-gradient(60% 50% at 100% 0%, rgba(153,112,255,.18), transparent 70%),
              radial-gradient(55% 45% at 0% 100%, rgba(79,219,245,.10), transparent 70%),
              linear-gradient(180deg, var(--bg1), var(--bg2)); padding:16px; overflow:hidden; }
@container (min-width: 640px) { .root { padding:28px; } }
.head { display:flex; align-items:flex-end; justify-content:space-between; gap:12px; flex-wrap:wrap; margin-bottom:16px; }
.over { font-size:12px; font-weight:600; letter-spacing:1.1px; text-transform:uppercase; color:var(--cyan); }
.title { font-family:var(--num); font-size:30px; font-weight:700; margin-top:2px; }
.pills { display:flex; gap:8px; flex-wrap:wrap; }
.pill { display:inline-flex; align-items:center; gap:6px; height:30px; padding:0 12px; border-radius:15px;
  background:rgba(255,255,255,.10); border:1px solid rgba(255,255,255,.18); font-size:12px; font-weight:600; color:var(--sec); }
.dot { width:8px; height:8px; border-radius:50%; background:currentColor; box-shadow:0 0 8px currentColor; }
.grid { display:grid; gap:16px; grid-template-columns:1fr; }
@container (min-width: 640px) { .grid { grid-template-columns:1fr 1fr; } .span2 { grid-column:span 2; } }
@container (min-width: 1000px) { .grid { grid-template-columns:1fr 1fr 1fr; } .span2 { grid-column:span 2; } .span3 { grid-column:span 3; } }
.card { background:var(--card); border:1px solid var(--stroke); border-radius:26px; padding:18px; backdrop-filter:blur(20px);
  -webkit-backdrop-filter:blur(20px); min-width:0; }
.ctitle { display:flex; align-items:center; justify-content:space-between; gap:8px; font-size:12px; font-weight:600;
  letter-spacing:1.1px; text-transform:uppercase; color:var(--sec); margin-bottom:14px; }
.ctitle ha-icon { --mdc-icon-size:16px; margin-right:6px; color:var(--cyan); }
.ctitle .l { display:flex; align-items:center; }
.ctitle .st { display:flex; flex-direction:column; align-items:flex-end; text-transform:none; letter-spacing:0; line-height:1.1; }
.eatday { font-family:ui-rounded, system-ui; font-size:24px; font-weight:800; text-shadow:0 0 16px currentColor; white-space:nowrap; }
.eatsub { font-size:11px; font-weight:600; color:rgba(255,255,255,.85); margin-top:3px; text-align:right; }
.banner { border-radius:18px; padding:12px 16px; margin-bottom:16px; font-size:14px; font-weight:600; display:flex; gap:10px; align-items:center; }
.banner.warn { background:linear-gradient(90deg, var(--red), var(--orange)); box-shadow:0 0 24px rgba(255,84,107,.35); }
.banner.hint { background:linear-gradient(90deg, var(--orange), var(--yellow)); color:#1a1300; }
.banner.info { display:block; line-height:1.45; background:rgba(61,237,158,.12); border:1px solid rgba(61,237,158,.45); color:#fff; font-weight:500; }
.banner.info b { color:var(--green); font-weight:700; }
.hero { display:grid; gap:18px; grid-template-columns:1fr; align-items:center; }
@container (min-width: 640px) { .hero { grid-template-columns: minmax(300px, 1.25fr) 1fr; } }
.feeder { width:100%; max-width:440px; margin:0 auto; display:block; overflow:visible; }
.disc { transition: transform 1.2s cubic-bezier(.4,.1,.2,1); transform-origin:150px 150px; }
.lbl { transition: transform 1.2s cubic-bezier(.4,.1,.2,1); }
.lid { transition: transform .9s cubic-bezier(.4,.1,.2,1), opacity .9s; transform-origin:150px 150px; }
.lid.open { transform: translateY(46px) scale(.92); opacity:0; }
.tray-front { transition: filter .6s, opacity .6s; }
.glow { animation: breathe 2.4s ease-in-out infinite; }
@keyframes breathe { 0%,100% { filter: drop-shadow(0 0 6px rgba(61,237,158,.55)); } 50% { filter: drop-shadow(0 0 18px rgba(61,237,158,.95)); } }
.spin { animation: wob 1.2s ease-in-out infinite; }
@keyframes wob { 0%,100% { opacity:1 } 50% { opacity:.55 } }
.ring { transition: stroke-dashoffset 1s linear; }
.controls { display:flex; flex-direction:column; gap:14px; }
.lab { font-size:12px; font-weight:600; letter-spacing:1.1px; text-transform:uppercase; color:var(--sec); margin-bottom:8px; }
.chips { display:flex; flex-wrap:wrap; gap:8px; }
.chip { height:36px; min-width:44px; padding:0 14px; border-radius:18px; border:1px solid rgba(255,255,255,.16);
  background:rgba(255,255,255,.06); color:#fff; font:600 14px var(--num); cursor:pointer; display:inline-flex; align-items:center; gap:6px; }
.chip:hover { background:rgba(255,255,255,.12); }
.chip.on { background:var(--green); border-color:var(--green); color:#000; box-shadow:0 0 14px rgba(61,237,158,.45); }
.chip .sw { width:10px; height:10px; border-radius:50%; }
.stepper { display:inline-flex; align-items:center; gap:4px; background:rgba(255,255,255,.06); border:1px solid rgba(255,255,255,.16);
  border-radius:18px; height:36px; padding:0 4px; }
.stepper button { width:28px; height:28px; border-radius:14px; border:0; background:rgba(255,255,255,.10); color:#fff; font-size:16px; cursor:pointer; }
.stepper input { width:54px; background:transparent; border:0; color:#fff; text-align:center; font:700 15px var(--num); -moz-appearance:textfield; }
.stepper input::-webkit-outer-spin-button, .stepper input::-webkit-inner-spin-button { -webkit-appearance:none; margin:0; }
.main { height:54px; border-radius:27px; border:0; cursor:pointer; font:700 17px var(--num); color:#000;
  background:linear-gradient(90deg, var(--green), var(--cyan)); box-shadow:0 6px 24px rgba(61,237,158,.30); width:100%; }
.main.close { background:linear-gradient(90deg, var(--red), var(--orange)); color:#fff; box-shadow:0 6px 24px rgba(255,84,107,.35); }
.main:disabled { opacity:.5; cursor:default; }
.row2 { display:flex; gap:10px; }
.sec.reopen { flex:none; width:100%; min-height:44px; }
.sec { flex:1; height:44px; border-radius:22px; border:1px solid rgba(255,255,255,.16); background:rgba(255,255,255,.06);
  color:#fff; font:600 14px var(--txt); cursor:pointer; display:flex; align-items:center; justify-content:center; gap:8px; }
.sec ha-icon { --mdc-icon-size:18px; color:var(--cyan); }
.sec:disabled { opacity:.45; cursor:default; }
.big { font-family:var(--num); font-weight:700; font-size:44px; line-height:1; font-variant-numeric:tabular-nums; }
.sub { color:var(--sec); font-size:14px; margin-top:6px; }
.tiny { color:var(--ter); font-size:12px; margin-top:4px; }
.plaque { display:inline-flex; align-items:center; gap:6px; margin-top:12px; height:28px; padding:0 12px; border-radius:14px;
  background:rgba(255,255,255,.10); border:1px solid rgba(255,255,255,.35); font-size:12px; font-weight:600; }
.list { display:flex; flex-direction:column; gap:10px; }
.meal { display:grid; grid-template-columns:auto 1fr auto; gap:14px; align-items:center; padding:12px 14px; border-radius:18px;
  background:rgba(255,255,255,.04); border:1px solid rgba(255,255,255,.07); cursor:pointer; }
.meal:hover { background:rgba(255,255,255,.07); }
.meal.off { opacity:.45; }
.meal .t { font:700 26px var(--num); font-variant-numeric:tabular-nums; }
.meal .n { font-weight:600; font-size:15px; }
.meal .m { display:flex; gap:6px; align-items:center; flex-wrap:wrap; margin-top:4px; color:var(--sec); font-size:12px; }
.dd { display:flex; gap:3px; }
.dd span { width:18px; height:18px; border-radius:9px; font-size:9px; font-weight:700; display:flex; align-items:center; justify-content:center;
  background:rgba(255,255,255,.06); color:var(--ter); }
.dd span.on { background:rgba(61,237,158,.22); color:var(--green); }
.tb { display:inline-flex; align-items:center; justify-content:center; height:20px; padding:0 8px; border-radius:10px; font-size:11px; font-weight:700; color:#000; }
.toggle { position:relative; width:50px; height:30px; border-radius:15px; background:rgba(255,255,255,.14); border:0; cursor:pointer; flex:none; transition:background .25s; }
.toggle::after { content:""; position:absolute; top:3px; left:3px; width:24px; height:24px; border-radius:12px; background:#fff; transition:transform .25s; }
.toggle.on { background:var(--green); }
.toggle.on::after { transform:translateX(20px); }
.add { height:34px; padding:0 14px; border-radius:17px; border:0; cursor:pointer; font:700 13px var(--txt); color:#000;
  background:linear-gradient(90deg, var(--green), var(--cyan)); text-transform:none; letter-spacing:0; }
.empty { color:var(--ter); font-size:14px; padding:18px 4px; text-align:center; }
.week { display:grid; grid-template-columns:28px repeat(7, 1fr); gap:6px; }
.week .hdr { text-align:center; font-size:11px; font-weight:700; color:var(--sec); padding-bottom:4px; }
.week .hdr.today { color:var(--green); }
.week .axis { position:relative; height:240px; }
.week .axis span { position:absolute; right:2px; font-size:10px; color:var(--ter); transform:translateY(-50%); }
.week .col { position:relative; height:240px; border-radius:12px; background:rgba(255,255,255,.035); border:1px solid rgba(255,255,255,.05); }
.week .col.today { border-color:rgba(61,237,158,.45); background:rgba(61,237,158,.05); }
.week .gl { position:absolute; left:0; right:0; height:1px; background:rgba(255,255,255,.05); }
.week .now { position:absolute; left:-3px; right:-3px; height:2px; background:var(--red); box-shadow:0 0 6px var(--red); border-radius:1px; }
.week .ev { position:absolute; left:3px; right:3px; min-height:6px; border-radius:4px; }
.week .ev.off { opacity:.25; }
.legend { display:flex; gap:14px; flex-wrap:wrap; margin-top:12px; font-size:12px; color:var(--sec); }
.legend i { display:inline-block; width:10px; height:10px; border-radius:5px; margin-right:6px; vertical-align:-1px; }
.hist { display:flex; flex-direction:column; gap:8px; }
.hrow { display:grid; grid-template-columns:auto 1fr auto; gap:12px; align-items:center; padding:10px 12px; border-radius:14px; background:rgba(255,255,255,.035); }
.hrow .w { font:700 15px var(--num); font-variant-numeric:tabular-nums; }
.hrow .d { font-size:12px; color:var(--sec); }
.hrow .r { text-align:right; font:600 13px var(--num); }
.hrow.err { background:rgba(255,84,107,.10); }
.bars { display:flex; align-items:flex-end; gap:6px; height:70px; margin-bottom:14px; }
.bars div { flex:1; display:flex; flex-direction:column; align-items:center; gap:4px; }
.bars b { width:100%; border-radius:6px 6px 3px 3px; background:linear-gradient(180deg, var(--cyan), rgba(79,219,245,.25)); min-height:3px; }
.bars span { font-size:10px; color:var(--ter); }
.kv { display:grid; grid-template-columns:1fr 1fr; gap:10px; }
.tile { border-radius:18px; background:rgba(255,255,255,.04); border:1px solid rgba(255,255,255,.07); padding:12px; }
.tile .v { font:700 22px var(--num); }
.tile .u { font-size:11px; letter-spacing:1px; text-transform:uppercase; color:var(--ter); margin-top:2px; }
.layer { font-family:var(--txt); color:#fff; }
.modal { position:fixed; inset:0; background:rgba(3,3,8,.72); backdrop-filter:blur(6px); -webkit-backdrop-filter:blur(6px);
  display:flex; align-items:center; justify-content:center; z-index:10; padding:16px; }
.dialog { width:100%; max-width:460px; max-height:92vh; overflow:auto; background:linear-gradient(180deg, #161a2e, #0b0d18);
  border:1px solid rgba(255,255,255,.12); border-radius:26px; padding:22px; box-shadow:0 20px 60px rgba(0,0,0,.6); }
.dialog h3 { margin:0 0 16px; font:700 22px var(--num); }
.field { margin-bottom:16px; }
.inp { width:100%; height:44px; border-radius:14px; border:1px solid rgba(255,255,255,.16); background:rgba(255,255,255,.06);
  color:#fff; padding:0 14px; font:600 16px var(--txt); color-scheme:dark; }
.inp.time { font:700 22px var(--num); width:140px; text-align:center; }
.actions { display:flex; gap:10px; margin-top:20px; flex-wrap:wrap; }
.actions .sec { flex:1; }
.del { color:var(--red) !important; border-color:rgba(255,84,107,.4) !important; }
.toast { position:fixed; left:50%; bottom:28px; transform:translateX(-50%); background:rgba(20,24,40,.95); border:1px solid rgba(255,255,255,.15);
  border-radius:16px; padding:12px 18px; font-size:14px; font-weight:600; z-index:20; box-shadow:0 10px 30px rgba(0,0,0,.5); }
.toast.bad { border-color:var(--red); color:#ffd5db; }
.err { color:var(--red); font-size:13px; margin-top:8px; }
`;

class PetlibroPilotCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._devices = null;
    this._loading = false;
    this._sig = "";
    this._discAngle = 0;
    this._dialog = null;
    this._pendingDuration = null;
    this._tick = null;
  }

  static getStubConfig() {
    return {};
  }

  setConfig(config) {
    this._config = config || {};
  }

  getCardSize() {
    return 12;
  }

  connectedCallback() {
    this._tick = setInterval(() => this._updateLive(), 1000);
  }

  disconnectedCallback() {
    clearInterval(this._tick);
  }

  set hass(hass) {
    this._hass = hass;
    const count = Object.values(hass.entities || {}).filter((e) => e.platform === "petlibro_pilot").length;
    if (!this._devices || count !== this._entityCount) {
      this._entityCount = count;
      this._fetch();
    }
    this._render();
    this._fetchEatHistory();
  }

  async _fetchEatHistory() {
    const id = this._dev?.entities?.eating_today;
    if (!id || this._eatLoading || (this._eatAt && Date.now() - this._eatAt < 30 * 60000)) return;
    this._eatLoading = true;
    try {
      const now = new Date();
      const start = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 7);
      const end = new Date(now.getFullYear(), now.getMonth(), now.getDate());
      const res = await this._hass.callWS({
        type: "history/history_during_period",
        start_time: start.toISOString(),
        end_time: end.toISOString(),
        entity_ids: [id],
        minimal_response: true,
        no_attributes: true,
        significant_changes_only: false,
      });
      this._eatDays = eatDays(res?.[id]);
      this._eatAt = Date.now();
    } catch (e) {
      this._eatAt = Date.now() - 25 * 60000; // in 5 min erneut versuchen
    }
    this._eatLoading = false;
    this._sig = "";
    this._render();
  }

  async _fetch() {
    if (this._loading || !this._hass) return;
    this._loading = true;
    try {
      this._devices = await this._hass.callWS({ type: "petlibro_pilot/devices" });
      this._error = null;
    } catch (e) {
      this._error = e.message || String(e);
    }
    this._loading = false;
    this._sig = "";
    this._render();
    this._fetchEatHistory();
  }

  _refetchSoon() {
    clearTimeout(this._refetchT);
    this._refetchT = setTimeout(() => this._fetch(), 1500);
    setTimeout(() => this._fetch(), 4000);
  }

  get _dev() {
    if (!this._devices || !this._devices.length) return null;
    const want = this._config?.device_id;
    return this._devices.find((d) => d.device_id === want) || this._devices[0];
  }

  _st(key) {
    const id = this._dev?.entities?.[key];
    return id ? this._hass.states[id] : undefined;
  }

  _model() {
    const d = this._dev;
    const status = this._st("status");
    const pos = Number(this._st("plate_position")?.state);
    const closeAt = this._st("close_at")?.state;
    const next = this._st("next_feeding");
    const hist = this._st("last_feeding")?.attributes?.verlauf || d.history || [];
    const schedules = (d.schedules || []).map((s) => {
      const sw = s.entity_id ? this._hass.states[s.entity_id] : undefined;
      return { ...s, enabled: sw ? sw.state === "on" : s.enabled };
    });
    schedules.sort((a, b) => a.time.localeCompare(b.time));
    return {
      name: d.name,
      model: d.model,
      status: status?.state || "unavailable",
      statusAttr: status?.attributes || {},
      pos: [1, 2, 3].includes(pos) ? pos : null,
      closeAt: closeAt && !["unknown", "unavailable"].includes(closeAt) ? new Date(closeAt) : null,
      openedAt: status?.attributes?.geoeffnet_um ? new Date(status.attributes.geoeffnet_um) : null,
      next: next && !["unknown", "unavailable"].includes(next.state) ? { at: new Date(next.state), ...next.attributes } : null,
      master: this._st("schedules")?.state === "on",
      plate: Number(this._st("plate")?.state) || d.manual_plate || 1,
      duration: Number(this._st("duration")?.state) || d.manual_duration || 30,
      online: this._st("online")?.state === "on",
      blocked: this._st("door_blocked")?.state === "on",
      lidOpen: this._st("open_state")?.state === "on",
      eating: (() => {
        const e = this._st("eating_today");
        const v = e ? Number(e.state) : d.eating_today_min;
        return Number.isFinite(v) ? { min: v, count: e?.attributes?.mahlzeiten_heute ?? d.eating_count_today } : null;
      })(),
      // auf 5 min gerundet, damit die Karte nicht jede Sekunde neu zeichnet
      eatCmp: (() => {
        const now = new Date();
        now.setMinutes(now.getMinutes() - (now.getMinutes() % 5), 0, 0);
        return this._eatDays ? eatCompare(this._eatDays, now) : null;
      })(),
      battery: Number(this._st("battery")?.state),
      wifi: this._st("wifi_rssi")?.state,
      schedules,
      history: hist,
      trays: Object.fromEntries(
        [1, 2, 3].map((k) => {
          const st = this._st(`tray_${k}_eaten`);
          const sec = st ? Number(st.attributes?.sekunden ?? Math.round(Number(st.state) * 60)) : d.trays?.[k]?.eaten_s;
          const at = st ? st.attributes?.befuellt_um : d.trays?.[k]?.refilled_at;
          return [k, Number.isFinite(sec) ? { sec, refilled: at ? new Date(at) : null } : null];
        })
      ),
    };
  }

  _render() {
    if (!this._hass) return;
    if (!this.shadowRoot.querySelector(".root")) {
      this.shadowRoot.innerHTML = `<style>${STYLE}</style><div class="root"><div class="body"></div></div><div class="layer"></div>`;
      this.shadowRoot.addEventListener("click", (ev) => this._onClick(ev));
      this.shadowRoot.addEventListener("change", (ev) => this._onChange(ev));
    }
    const body = this.shadowRoot.querySelector(".body");
    if (this._error && !this._devices) {
      body.innerHTML = `<div class="card">Petlibro Pilot: ${esc(this._error)}</div>`;
      return;
    }
    if (!this._dev) {
      body.innerHTML = `<div class="empty">${this._devices ? "Kein Wet Feeder gefunden." : "Lade …"}</div>`;
      return;
    }
    const m = this._model();
    const sig = JSON.stringify([m, this._pendingDuration]);
    if (sig === this._sig) return;
    this._sig = sig;
    if (!body.querySelector(".svgwrap")) {
      body.innerHTML = this._skeleton();
    }
    this._renderHead(m);
    this._renderFeeder(m);
    this._renderControls(m);
    this._renderNext(m);
    this._renderPlan(m);
    this._renderWeek(m);
    this._renderHistory(m);
    this._renderDevice(m);
    this._updateLive();
  }

  _skeleton() {
    const sectors = [1, 2, 3]
      .map((k) => {
        const a = 180 + (k - 1) * 120;
        const [lx, ly] = polar(150, 150, 95, a);
        // Schalen lückenlos (je 120°), einheitliche dunkle Trennfugen über den Rand
        return `<g class="tray" data-k="${k}">
            <path class="tpath" d="${sector(150, 150, 58, 128, a - 60, a + 60)}" stroke="#0b0d18" stroke-width="3" stroke-linejoin="round"/>
            <path class="tedge" d="${arc(150, 150, 125, a - 56, a + 56)}" fill="none" stroke-width="3.5" stroke-linecap="round" opacity="0"/>
            <g class="lbl" data-k="${k}" style="transform-origin:${lx}px ${ly}px">
              <text x="${lx}" y="${ly - 12}" text-anchor="middle" class="tnum" font-family="ui-rounded, system-ui" font-weight="700" font-size="26">${k}</text>
              <text x="${lx}" y="${ly + 6}" text-anchor="middle" class="teat" font-family="ui-rounded, system-ui" font-weight="700" font-size="13" fill="#B2F259"></text>
              <text x="${lx}" y="${ly + 20}" text-anchor="middle" class="tnext" font-family="ui-rounded, system-ui" font-weight="600" font-size="10" fill="rgba(255,255,255,.55)"></text>
            </g>
          </g>`;
      })
      .join("");
    const lid = sector(150, 150, 56, 131, 180 - 61, 180 + 61);
    return `
      <div class="head">
        <div><div class="over"></div><div class="title"></div></div>
        <div class="pills"></div>
      </div>
      <div class="banners"></div>
      <div class="grid">
        <div class="card span2">
          <div class="ctitle"><span class="l"><ha-icon icon="mdi:bowl-mix"></ha-icon>Futterautomat</span><span class="st"></span></div>
          <div class="hero">
            <div class="svgwrap">
              <svg class="feeder" viewBox="0 0 300 300">
                <defs>
                  <radialGradient id="body" cx="50%" cy="40%" r="60%">
                    <stop offset="0%" stop-color="rgba(255,255,255,.10)"/><stop offset="100%" stop-color="rgba(255,255,255,.03)"/>
                  </radialGradient>
                  <linearGradient id="lidg" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stop-color="#2a2f4a"/><stop offset="100%" stop-color="#151827"/>
                  </linearGradient>
                </defs>
                <circle cx="150" cy="150" r="147" fill="url(#body)" stroke="rgba(255,255,255,.14)" stroke-width="1.5"/>
                <circle cx="150" cy="150" r="133" fill="#0b0d18" stroke="rgba(255,255,255,.06)"/>
                <g class="disc">${sectors}</g>
                <g class="lid"><path d="${lid}" fill="url(#lidg)" stroke="rgba(255,255,255,.18)" stroke-width="1"/>
                  <text class="lidtxt" x="150" y="244" text-anchor="middle" font-size="10" font-weight="700" letter-spacing="1.5" fill="rgba(255,255,255,.5)">DECKEL ZU</text>
                  <text class="lideat" x="150" y="263" text-anchor="middle" font-family="ui-rounded, system-ui" font-size="13" font-weight="700" fill="#B2F259"></text></g>
                <circle cx="150" cy="150" r="52" fill="#0b0d18" stroke="rgba(255,255,255,.12)"/>
                <circle class="ring" cx="150" cy="150" r="52" fill="none" stroke="#3DED9E" stroke-width="5" stroke-linecap="round"
                  transform="rotate(-90 150 150)" stroke-dasharray="326.7" stroke-dashoffset="326.7"/>
                <text class="hubtop" x="150" y="143" text-anchor="middle" font-size="10" font-weight="700" letter-spacing="1.2" fill="rgba(255,255,255,.55)"></text>
                <text class="hubmid" x="150" y="163" text-anchor="middle" font-family="ui-rounded, system-ui" font-size="17" font-weight="700" fill="#fff"></text>
              </svg>
            </div>
            <div class="controls"></div>
          </div>
        </div>
        <div class="card next"></div>
        <div class="card span2 plan"></div>
        <div class="card week-card"></div>
        <div class="card span2 history"></div>
        <div class="card device"></div>
      </div>`;
  }

  _renderHead(m) {
    const r = this.shadowRoot;
    r.querySelector(".over").textContent = `Petlibro · ${m.model || "Wet Feeder"}`;
    r.querySelector(".title").textContent = m.name;
    const st = STATUS[m.status] || { label: "Nicht verfügbar", color: "rgba(255,255,255,.35)" };
    r.querySelector(".pills").innerHTML = `
      <span class="pill" style="color:${m.online ? "var(--green)" : "var(--red)"}"><span class="dot"></span>${m.online ? "Online" : "Offline"}</span>
      <span class="pill" style="color:${st.color}"><span class="dot"></span>${st.label}</span>
      <span class="pill" style="color:${m.master ? "var(--cyan)" : "var(--ter)"}"><span class="dot"></span>Zeitpläne ${m.master ? "an" : "aus"}</span>`;
    const banners = [];
    if (m.blocked) banners.push(`<div class="banner warn">⚠︎ Deckel blockiert – bitte am Gerät prüfen.</div>`);
    if (m.statusAttr.hinweis && m.statusAttr.hinweis !== m.statusAttr.letzter_fehler)
      banners.push(`<div class="banner hint">${esc(m.statusAttr.hinweis)}</div>`);
    if (["fehler", "offen"].includes(m.status) && m.statusAttr.letzter_fehler)
      banners.push(`<div class="banner warn">⚠︎ ${esc(m.statusAttr.letzter_fehler)}</div>`);
    if (m.status === "offen") {
      const since = m.openedAt ? `seit ${hm(m.openedAt)}` : "";
      const until = m.closeAt ? ` · schließt ${hm(m.closeAt)}` : " · Ende bestimmt die Petlibro-App";
      const grund = m.statusAttr.grund || "unbekannt";
      banners.push(
        `<div class="banner info">Kachel ${m.statusAttr.kachel ?? m.pos ?? "?"} offen ${since} – geöffnet über <b>${esc(grund)}</b>${until}${m.statusAttr.gefressen_s ? ` · gefressen <b>${eatText(m.statusAttr.gefressen_s)}</b>` : ""}</div>`
      );
    }
    if (!m.online) banners.push(`<div class="banner hint">Gerät ist offline – Befehle kommen erst an, wenn es wieder verbunden ist.</div>`);
    r.querySelector(".banners").innerHTML = banners.join("");
    const cmp = m.eatCmp;
    const today = m.eating?.min;
    const sub = cmp ? `heute · Ø ${minText(cmp.expected)} bis jetzt` : "heute gefressen";
    r.querySelector(".ctitle .st").innerHTML = m.eating
      ? `<span class="eatday" style="color:${eatColor(today, cmp)}">${minText(today)}</span><span class="eatsub" title="${cmp ? `Ø ganzer Tag ${minText(cmp.dayAvg)} (letzte ${cmp.days} Tage)` : ""}">${sub}</span>`
      : "";
  }

  _renderFeeder(m) {
    const r = this.shadowRoot;
    const pos = m.pos || 1;
    let target = -(pos - 1) * 120;
    while (target - this._discAngle > 180) target -= 360;
    while (target - this._discAngle < -180) target += 360;
    this._discAngle = target;
    r.querySelector(".disc").style.transform = `rotate(${target}deg)`;
    const open = m.status === "offen" || m.lidOpen;
    const busy = ["dreht", "oeffnet", "schliesst"].includes(m.status);
    const nextByTray = {};
    m.schedules
      .filter((s) => s.enabled && m.master)
      .forEach((s) => {
        if (!nextByTray[s.plate]) nextByTray[s.plate] = s.time;
      });
    r.querySelectorAll(".tray").forEach((g) => {
      const k = Number(g.dataset.k);
      const front = k === pos;
      const path = g.querySelector(".tpath");
      const edge = g.querySelector(".tedge");
      const col = TRAY_COLOR[k];
      path.setAttribute("fill", front && open ? "rgba(61,237,158,.26)" : `${col}${front ? "30" : "18"}`);
      edge.setAttribute("stroke", front && open ? "#3DED9E" : col);
      edge.setAttribute("opacity", front ? "1" : "0.35");
      edge.classList.toggle("glow", front && open);
      g.classList.toggle("spin", front && busy);
      const lbl = g.querySelector(".lbl");
      lbl.style.transform = `rotate(${-target}deg)`;
      g.querySelector(".tnum").setAttribute("fill", front && open ? "#3DED9E" : col);
      g.querySelector(".tnext").textContent = nextByTray[k] || "";
      const tr = m.trays[k];
      g.querySelector(".teat").textContent = tr ? `${eatShort(tr.sec)} gefr.` : "";
    });
    r.querySelector(".lid").classList.toggle("open", open);
    r.querySelector(".lidtxt").textContent = m.pos ? `KACHEL ${m.pos} · DECKEL ${open ? "OFFEN" : "ZU"}` : `DECKEL ${open ? "OFFEN" : "ZU"}`;
    // Der Deckel verdeckt die Beschriftung der vorderen Schale – Werte darauf wiederholen.
    const ft = m.trays[pos];
    const parts = [ft ? `${eatShort(ft.sec)} gefr.` : "", nextByTray[pos] ? `nächste ${nextByTray[pos]}` : ""].filter(Boolean);
    r.querySelector(".lideat").textContent = parts.join(" · ");
  }

  _renderControls(m) {
    const open = m.status === "offen";
    const busy = ["dreht", "oeffnet", "schliesst"].includes(m.status);
    const dur = this._pendingDuration ?? m.duration;
    const plateChips = [1, 2, 3]
      .map(
        (k) =>
          `<button class="chip ${m.plate === k ? "on" : ""}" data-act="plate" data-v="${k}"><span class="sw" style="background:${TRAY_COLOR[k]}"></span>Kachel ${k}</button>`
      )
      .join("");
    const durChips = DURATION_PRESETS.map(
      (v) => `<button class="chip ${dur === v ? "on" : ""}" data-act="dur" data-v="${v}">${v < 60 ? v + " min" : v / 60 + " h"}</button>`
    ).join("");
    const main = open
      ? `<button class="main close" data-act="close" ${busy ? "disabled" : ""}>Jetzt schließen</button>`
      : `<button class="main" data-act="open" ${busy || !m.online ? "disabled" : ""}>${busy ? STATUS[m.status].label : `Kachel ${m.plate} öffnen · ${dur} min`}</button>`;
    this.shadowRoot.querySelector(".controls").innerHTML = `
      <div><div class="lab">Kachel</div><div class="chips">${plateChips}</div></div>
      <div><div class="lab">Offen für</div><div class="chips">${durChips}
        <span class="stepper"><button data-act="dstep" data-v="-1">−</button><input class="durin" type="number" min="1" max="720" value="${dur}"><button data-act="dstep" data-v="1">+</button></span></div></div>
      ${main}
      <div class="row2">
        <button class="sec" data-act="rotate" ${busy || !m.online ? "disabled" : ""}><ha-icon icon="mdi:rotate-left"></ha-icon>${open ? "Nächste Kachel" : "Weiterdrehen"}</button>
        <button class="sec" data-act="sound" ${!m.online ? "disabled" : ""}><ha-icon icon="mdi:bell-ring-outline"></ha-icon>Ton</button>
      </div>
      ${open ? `<button class="sec reopen" data-act="open" ${busy || !m.online ? "disabled" : ""} title="Öffnet Kachel ${m.plate} neu – hilft auch, wenn HA „offen“ zeigt, der Deckel aber zu ist oder das Gerät hängt"><ha-icon icon="mdi:bowl-mix"></ha-icon>Kachel ${m.plate} neu öffnen · ${dur} min</button>` : ""}
      <div><div class="lab">Neu befüllt</div><div class="chips">${[1, 2, 3]
        .map((k) => {
          const tr = m.trays[k];
          const tip = tr?.refilled ? `befüllt ${dayLabel(tr.refilled)} ${hm(tr.refilled)}` : "noch nie markiert – zählt ab heute 0 Uhr";
          return `<button class="chip" data-act="refill" data-v="${k}" title="${tip}"><span class="sw" style="background:${TRAY_COLOR[k]}"></span>Schale ${k}</button>`;
        })
        .join("")}<button class="chip" data-act="refill" data-v="all">Alle</button></div></div>`;
  }

  _renderNext(m) {
    const el = this.shadowRoot.querySelector(".next");
    const head = `<div class="ctitle"><span class="l"><ha-icon icon="mdi:calendar-clock"></ha-icon>Nächste Fütterung</span></div>`;
    if (!m.next) {
      el.innerHTML = `${head}<div class="big" style="color:var(--ter)">––:––</div>
        <div class="sub">${m.master ? "Kein aktiver Zeitplan" : "Zeitpläne sind ausgeschaltet"}</div>
        <button class="add" style="margin-top:16px" data-act="new">+ Mahlzeit anlegen</button>`;
      return;
    }
    const col = TRAY_COLOR[m.next.kachel] || "var(--cyan)";
    el.innerHTML = `${head}
      <div class="big" style="color:${col};text-shadow:0 0 18px ${col}55">${hm(m.next.at)}</div>
      <div class="sub">${dayLabel(m.next.at)} · ${esc(m.next.zeitplan || "")}</div>
      <div class="plaque"><span class="tb" style="background:${col}">Kachel ${m.next.kachel}</span>${m.next.dauer_min} min offen</div>
      <div class="tiny" data-until="${m.next.at.toISOString()}"></div>`;
  }

  _renderPlan(m) {
    const el = this.shadowRoot.querySelector(".plan");
    const rows = m.schedules.length
      ? m.schedules
          .map((s) => {
            const col = TRAY_COLOR[s.plate];
            const dd = DAYS.map((d) => `<span class="${s.weekdays.includes(d) ? "on" : ""}">${DAY_SHORT[d]}</span>`).join("");
            return `<div class="meal ${s.enabled && m.master ? "" : "off"}" data-act="edit" data-id="${s.id}">
              <div class="t" style="color:${col}">${s.time}</div>
              <div><div class="n">${esc(s.name)}</div>
                <div class="m"><span class="tb" style="background:${col}">K${s.plate}</span>${s.duration} min · ${daysText(s.weekdays)}</div>
                <div class="m dd">${dd}</div></div>
              <button class="toggle ${s.enabled ? "on" : ""}" data-act="toggle" data-entity="${s.entity_id || ""}" aria-label="Zeitplan an/aus"></button>
            </div>`;
          })
          .join("")
      : `<div class="empty">Noch keine Mahlzeiten geplant.</div>`;
    el.innerHTML = `
      <div class="ctitle"><span class="l"><ha-icon icon="mdi:food-variant"></ha-icon>Fütterungsplan</span>
        <span class="l" style="gap:10px">Alle <button class="toggle ${m.master ? "on" : ""}" data-act="master" aria-label="Alle Zeitpläne"></button>
        <button class="add" data-act="new">+ Mahlzeit</button></span></div>
      <div class="list">${rows}</div>`;
  }

  _renderWeek(m) {
    const el = this.shadowRoot.querySelector(".week-card");
    const today = DAYS[(new Date().getDay() + 6) % 7];
    const H = 240;
    const y = (t) => {
      const [h, mi] = t.split(":").map(Number);
      return ((h * 60 + mi) / 1440) * H;
    };
    const axis = [0, 6, 12, 18, 24].map((h) => `<span style="top:${(h / 24) * H}px">${h}</span>`).join("");
    const lines = [6, 12, 18].map((h) => `<div class="gl" style="top:${(h / 24) * H}px"></div>`).join("");
    const now = new Date();
    const nowY = ((now.getHours() * 60 + now.getMinutes()) / 1440) * H;
    const cols = DAYS.map((d) => {
      const evs = m.schedules
        .filter((s) => s.weekdays.includes(d))
        .map((s) => {
          const h = Math.max(6, (s.duration / 1440) * H);
          return `<div class="ev ${s.enabled && m.master ? "" : "off"}" title="${esc(s.name)} ${s.time} · K${s.plate}" style="top:${y(s.time)}px;height:${h}px;background:${TRAY_COLOR[s.plate]};box-shadow:0 0 8px ${TRAY_COLOR[s.plate]}88"></div>`;
        })
        .join("");
      return `<div class="col ${d === today ? "today" : ""}">${lines}${evs}${d === today ? `<div class="now" style="top:${nowY}px"></div>` : ""}</div>`;
    }).join("");
    const hdr = DAYS.map((d) => `<div class="hdr ${d === today ? "today" : ""}">${DAY_SHORT[d]}</div>`).join("");
    el.innerHTML = `
      <div class="ctitle"><span class="l"><ha-icon icon="mdi:calendar-week"></ha-icon>Wochenplan</span></div>
      <div class="week"><div></div>${hdr}<div class="axis">${axis}</div>${cols}</div>
      <div class="legend">${[1, 2, 3].map((k) => `<span><i style="background:${TRAY_COLOR[k]}"></i>Kachel ${k}</span>`).join("")}</div>`;
  }

  _renderHistory(m) {
    const el = this.shadowRoot.querySelector(".history");
    const days = [];
    for (let i = 6; i >= 0; i--) {
      const d = new Date();
      d.setHours(0, 0, 0, 0);
      d.setDate(d.getDate() - i);
      days.push(d);
    }
    const counts = days.map(
      (d) =>
        m.history.filter((h) => {
          if (h.error) return false;
          const t = new Date(h.opened_at);
          return t >= d && t < new Date(d.getTime() + 86400000);
        }).length
    );
    const max = Math.max(1, ...counts);
    const bars = days
      .map(
        (d, i) =>
          `<div><b style="height:${(counts[i] / max) * 52 + 3}px;${counts[i] ? "" : "opacity:.25"}"></b><span>${DAY_SHORT[DAYS[(d.getDay() + 6) % 7]]}</span></div>`
      )
      .join("");
    const src = (h) => {
      if (h.grund || h.reason) return h.grund || h.reason;
      const s = h.source || "";
      if (s.startsWith("zeitplan:")) return s.slice(9);
      return { knopf: "Hand", dienst: "Automation", restore: "Neustart", petlibro_app: "Petlibro-App / Gerät" }[s] || s || "–";
    };
    const rows = m.history.length
      ? m.history
          .slice(0, 8)
          .map((h) => {
            const t = new Date(h.opened_at);
            const col = TRAY_COLOR[h.plate] || "#fff";
            if (h.error)
              return `<div class="hrow err"><div><div class="w">${hm(t)}</div><div class="d">${dayLabel(t)}</div></div>
                <div><span class="tb" style="background:${col}">K${h.plate}</span> <span class="d">${esc(src(h))}</span><div class="d" style="color:var(--red)">${esc(h.error)}</div></div>
                <div class="r" style="color:var(--red)">Fehler</div></div>`;
            return `<div class="hrow"><div><div class="w">${hm(t)}</div><div class="d">${dayLabel(t)}</div></div>
              <div><span class="tb" style="background:${col}">K${h.plate}</span> <span class="d">${esc(src(h))}</span>
                ${h.eaten_s != null ? `<div class="d" style="color:var(--lime)">gefressen ${eatText(h.eaten_s)}</div>` : ""}</div>
              <div class="r">${h.minutes ?? "–"} min<div class="d">${h.planned ? `geplant ${h.planned}` : h.closed_by === "auto_4h" ? "nach 4 h zu" : h.closed_by === "extern" ? "außerhalb HA zu" : "offen"}</div></div></div>`;
          })
          .join("")
      : `<div class="empty">Noch keine Fütterungen aufgezeichnet.</div>`;
    const eat = m.eating ? ` · ${m.eating.min} min gefressen` : "";
    el.innerHTML = `<div class="ctitle"><span class="l"><ha-icon icon="mdi:history"></ha-icon>Verlauf</span><span>${counts[6]} heute${eat}</span></div>
      <div class="bars">${bars}</div><div class="hist">${rows}</div>`;
  }

  _renderDevice(m) {
    const el = this.shadowRoot.querySelector(".device");
    const bat = m.battery > 0 ? `${m.battery} %` : "Netz";
    const wifi = m.wifi && !["unknown", "unavailable"].includes(m.wifi) ? `${m.wifi} dBm` : "–";
    el.innerHTML = `<div class="ctitle"><span class="l"><ha-icon icon="mdi:information-outline"></ha-icon>Gerät</span></div>
      <div class="kv">
        <div class="tile"><div class="v" style="color:${m.online ? "var(--green)" : "var(--red)"}">${m.online ? "Online" : "Offline"}</div><div class="u">Verbindung</div></div>
        <div class="tile"><div class="v">${m.pos ?? "–"}</div><div class="u">Kachel vorne</div></div>
        <div class="tile"><div class="v">${bat}</div><div class="u">Strom</div></div>
        <div class="tile"><div class="v">${wifi}</div><div class="u">WLAN</div></div>
        <div class="tile"><div class="v" style="color:${m.blocked ? "var(--red)" : "var(--green)"}">${m.blocked ? "Blockiert" : "Frei"}</div><div class="u">Deckel</div></div>
        <div class="tile"><div class="v" style="color:var(--lime)">${m.eating ? `${m.eating.min} min` : "–"}</div><div class="u">Fresszeit heute${m.eating?.count != null ? ` · ${m.eating.count}×` : ""}</div></div>
        <div class="tile"><div class="v">${m.schedules.filter((s) => s.enabled).length}/${m.schedules.length}</div><div class="u">Zeitpläne aktiv</div></div>
      </div>`;
  }

  _updateLive() {
    const r = this.shadowRoot;
    if (!this._dev || !r.querySelector(".ring")) return;
    const status = this._st("status")?.state;
    const closeAt = this._st("close_at")?.state;
    const opened = this._st("status")?.attributes?.geoeffnet_um;
    const ring = r.querySelector(".ring");
    const top = r.querySelector(".hubtop");
    const mid = r.querySelector(".hubmid");
    const C = 326.7;
    if (status === "offen" && closeAt && !["unknown", "unavailable"].includes(closeAt)) {
      const end = new Date(closeAt).getTime();
      const start = opened ? new Date(opened).getTime() : end - 60000;
      const left = end - Date.now();
      const frac = Math.max(0, Math.min(1, left / Math.max(1, end - start)));
      ring.setAttribute("stroke-dashoffset", String(C * (1 - frac)));
      ring.setAttribute("stroke", left < 60000 ? "#FFCC47" : "#3DED9E");
      top.textContent = "SCHLIESST IN";
      mid.textContent = countdown(left);
    } else if (status === "offen" && opened) {
      ring.setAttribute("stroke-dashoffset", "0");
      ring.setAttribute("stroke", "#4FDBF5");
      top.textContent = "OFFEN SEIT";
      mid.textContent = sinceText(Date.now() - new Date(opened).getTime());
    } else {
      ring.setAttribute("stroke-dashoffset", String(C));
      top.textContent = "STATUS";
      mid.textContent = (STATUS[status] || { label: "–" }).label.replace(" …", "…");
    }
    r.querySelectorAll("[data-until]").forEach((el) => {
      el.textContent = untilText(new Date(el.dataset.until).getTime() - Date.now());
    });
  }

  // --- Aktionen ---------------------------------------------------------------

  async _call(domain, service, data, okText) {
    try {
      const res = await this._hass.callService(domain, service, data);
      if (okText) this._toast(okText);
      return res ?? true;
    } catch (e) {
      this._toast(e.message || String(e), true);
      return false;
    }
  }

  _toast(text, bad = false) {
    const layer = this.shadowRoot.querySelector(".layer");
    const t = document.createElement("div");
    t.className = `toast ${bad ? "bad" : ""}`;
    t.textContent = text;
    layer.appendChild(t);
    setTimeout(() => t.remove(), bad ? 6000 : 2500);
  }

  _setDuration(v) {
    const val = Math.max(1, Math.min(720, Math.round(v)));
    this._pendingDuration = val;
    this._sig = "";
    this._render();
    clearTimeout(this._durT);
    this._durT = setTimeout(async () => {
      await this._call("number", "set_value", { entity_id: this._dev.entities.duration, value: val });
      this._pendingDuration = null;
    }, 500);
  }

  _onChange(ev) {
    const t = ev.target;
    if (t.classList.contains("durin")) this._setDuration(Number(t.value) || 1);
  }

  async _onClick(ev) {
    const btn = ev.target.closest("[data-act]");
    if (!btn || btn.disabled) return;
    const act = btn.dataset.act;
    const e = this._dev?.entities || {};
    if (act !== "edit") ev.stopPropagation();
    switch (act) {
      case "plate":
        return this._call("select", "select_option", { entity_id: e.plate, option: btn.dataset.v });
      case "dur":
        return this._setDuration(Number(btn.dataset.v));
      case "dstep": {
        const cur = this._pendingDuration ?? (Number(this._st("duration")?.state) || 30);
        return this._setDuration(cur + Number(btn.dataset.v));
      }
      case "open":
        if (this._pendingDuration != null) {
          clearTimeout(this._durT);
          await this._call("number", "set_value", { entity_id: e.duration, value: this._pendingDuration });
          this._pendingDuration = null;
        }
        return this._call("button", "press", { entity_id: e.open }, "Wird geöffnet …");
      case "close":
        return this._call("button", "press", { entity_id: e.close }, "Wird geschlossen …");
      case "rotate":
        return this._call("button", "press", { entity_id: e.rotate }, "Dreht eine Kachel weiter …");
      case "sound":
        return this._call("button", "press", { entity_id: e.sound }, "Ton wird abgespielt");
      case "refill": {
        const v = btn.dataset.v;
        const id = e[v === "all" ? "refill_all" : `refill_${v}`];
        if (!id) return;
        return this._call("button", "press", { entity_id: id }, v === "all" ? "Alle Schalen neu befüllt" : `Schale ${v} neu befüllt`);
      }
      case "master":
        return this._call("switch", "toggle", { entity_id: e.schedules });
      case "toggle":
        if (btn.dataset.entity) return this._call("switch", "toggle", { entity_id: btn.dataset.entity });
        return;
      case "new":
        return this._openDialog(null);
      case "edit": {
        if (ev.target.closest(".toggle")) return;
        const s = this._model().schedules.find((x) => x.id === btn.dataset.id);
        return this._openDialog(s);
      }
      default:
        return this._dialogAction(act, btn);
    }
  }

  // --- Dialog -----------------------------------------------------------------

  _openDialog(s) {
    this._dialog = s
      ? { id: s.id, name: s.name, time: s.time, weekdays: [...s.weekdays], plate: s.plate, duration: s.duration, enabled: s.enabled, confirm: false }
      : { id: null, name: "", time: "08:00", weekdays: [...DAYS], plate: this._model().plate, duration: this._model().duration, enabled: true, confirm: false };
    this._renderDialog();
  }

  _renderDialog() {
    const layer = this.shadowRoot.querySelector(".layer");
    layer.querySelector(".modal")?.remove();
    const d = this._dialog;
    if (!d) return;
    const days = DAYS.map((x) => `<button class="chip ${d.weekdays.includes(x) ? "on" : ""}" data-act="d-day" data-v="${x}">${DAY_SHORT[x]}</button>`).join("");
    const presets = [
      ["Täglich", DAYS],
      ["Werktags", DAYS.slice(0, 5)],
      ["Wochenende", DAYS.slice(5)],
    ]
      .map(([l, v]) => `<button class="chip" data-act="d-preset" data-v="${v.join(",")}">${l}</button>`)
      .join("");
    const plates = [1, 2, 3]
      .map((k) => `<button class="chip ${d.plate === k ? "on" : ""}" data-act="d-plate" data-v="${k}"><span class="sw" style="background:${TRAY_COLOR[k]}"></span>Kachel ${k}</button>`)
      .join("");
    const durs = DIALOG_PRESETS.map((v) => `<button class="chip ${d.duration === v ? "on" : ""}" data-act="d-dur" data-v="${v}">${v < 60 ? v + " min" : v / 60 + " h"}</button>`).join("");
    const modal = document.createElement("div");
    modal.className = "modal";
    modal.innerHTML = `<div class="dialog" role="dialog" aria-modal="true">
      <h3>${d.id ? "Mahlzeit bearbeiten" : "Neue Mahlzeit"}</h3>
      <div class="field"><div class="lab">Name</div><input class="inp d-name" maxlength="40" placeholder="z. B. Frühstück" value="${esc(d.name)}"></div>
      <div class="field"><div class="lab">Uhrzeit</div><input class="inp time d-time" type="time" value="${esc(d.time)}"></div>
      <div class="field"><div class="lab">Wochentage</div><div class="chips">${days}</div><div class="chips" style="margin-top:8px">${presets}</div></div>
      <div class="field"><div class="lab">Kachel</div><div class="chips">${plates}</div></div>
      <div class="field"><div class="lab">Offen für</div><div class="chips">${durs}
        <span class="stepper"><button data-act="d-step" data-v="-1">−</button><input class="d-durin" type="number" min="1" max="720" value="${d.duration}"><button data-act="d-step" data-v="1">+</button></span></div></div>
      <div class="field" style="display:flex;align-items:center;justify-content:space-between"><div class="lab" style="margin:0">Aktiv</div>
        <button class="toggle ${d.enabled ? "on" : ""}" data-act="d-enabled"></button></div>
      <div class="err d-err"></div>
      <div class="actions">
        ${d.id ? `<button class="sec del" data-act="d-delete">${d.confirm ? "Wirklich löschen?" : "Löschen"}</button>` : ""}
        <button class="sec" data-act="d-cancel">Abbrechen</button>
        <button class="main" style="flex:2;height:44px;font-size:15px" data-act="d-save">Speichern</button>
      </div></div>`;
    modal.addEventListener("click", (ev) => {
      if (ev.target === modal) {
        this._dialog = null;
        modal.remove();
        return;
      }
      const btn = ev.target.closest("[data-act]");
      if (btn) {
        ev.stopPropagation();
        this._dialogAction(btn.dataset.act, btn);
      }
    });
    modal.addEventListener("input", () => this._readDialogInputs());
    layer.appendChild(modal);
  }

  _readDialogInputs() {
    const r = this.shadowRoot;
    const d = this._dialog;
    if (!d) return;
    d.name = r.querySelector(".d-name")?.value ?? d.name;
    d.time = r.querySelector(".d-time")?.value || d.time;
    const dv = Number(r.querySelector(".d-durin")?.value);
    if (dv) d.duration = Math.max(1, Math.min(720, Math.round(dv)));
  }

  async _dialogAction(act, btn) {
    const d = this._dialog;
    if (!d) return;
    this._readDialogInputs();
    switch (act) {
      case "d-day": {
        const v = btn.dataset.v;
        d.weekdays = d.weekdays.includes(v) ? d.weekdays.filter((x) => x !== v) : [...d.weekdays, v];
        d.weekdays = DAYS.filter((x) => d.weekdays.includes(x));
        return this._renderDialog();
      }
      case "d-preset":
        d.weekdays = btn.dataset.v.split(",");
        return this._renderDialog();
      case "d-plate":
        d.plate = Number(btn.dataset.v);
        return this._renderDialog();
      case "d-dur":
        d.duration = Number(btn.dataset.v);
        return this._renderDialog();
      case "d-step":
        d.duration = Math.max(1, Math.min(720, d.duration + Number(btn.dataset.v)));
        return this._renderDialog();
      case "d-enabled":
        d.enabled = !d.enabled;
        return this._renderDialog();
      case "d-cancel":
        this._dialog = null;
        return this._renderDialog();
      case "d-delete": {
        if (!d.confirm) {
          d.confirm = true;
          return this._renderDialog();
        }
        const ok = await this._call("petlibro_pilot", "delete_schedule", { schedule_id: d.id }, "Mahlzeit gelöscht");
        if (ok) {
          this._dialog = null;
          this._renderDialog();
          this._refetchSoon();
        }
        return;
      }
      case "d-save": {
        const errEl = this.shadowRoot.querySelector(".d-err");
        if (!d.name.trim()) return (errEl.textContent = "Bitte einen Namen eingeben.");
        if (!d.weekdays.length) return (errEl.textContent = "Mindestens einen Wochentag wählen.");
        if (!/^\d{1,2}:\d{2}/.test(d.time)) return (errEl.textContent = "Bitte eine Uhrzeit wählen.");
        const payload = { name: d.name.trim(), weekdays: d.weekdays, time: d.time.slice(0, 5), plate: d.plate, duration: d.duration, enabled: d.enabled };
        const ok = d.id
          ? await this._call("petlibro_pilot", "update_schedule", { schedule_id: d.id, ...payload }, "Gespeichert")
          : await this._call("petlibro_pilot", "add_schedule", { device_id: this._dev.device_id, ...payload }, "Mahlzeit angelegt");
        if (ok) {
          this._dialog = null;
          this._renderDialog();
          this._refetchSoon();
        }
        return;
      }
      default:
    }
  }
}

if (!customElements.get("petlibro-pilot-card")) {
  customElements.define("petlibro-pilot-card", PetlibroPilotCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "petlibro-pilot-card",
    name: "Petlibro Pilot",
    description: "Wet Feeder mit Kacheln, Fütterungsplan, Wochenübersicht und Verlauf",
    preview: false,
  });
  console.info(`%c PETLIBRO-PILOT-CARD %c ${CARD_VERSION} `, "background:#3DED9E;color:#000;font-weight:700", "color:#4FDBF5");
}
