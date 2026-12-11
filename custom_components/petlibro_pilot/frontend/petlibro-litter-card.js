/* Petlibro Pilot – Dashboard-Karte für das Katzenklo (Luma Smart Litter Box), Healthmirror-Stil. */

const LITTER_CARD_VERSION = "0.5.2";

const LSTATUS = {
  bereit: { label: "Bereit", color: "#3DED9E" },
  arbeitet: { label: "Arbeitet …", color: "#FFCC47" },
  angehalten: { label: "Angehalten", color: "#FF546B" },
  offline: { label: "Offline", color: "rgba(255,255,255,.35)" },
};

const lesc = (v) =>
  String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const lhm = (d) => d.toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" });

function ldayLabel(date) {
  const now = new Date();
  const d0 = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const d1 = new Date(date.getFullYear(), date.getMonth(), date.getDate());
  const diff = Math.round((d1 - d0) / 86400000);
  if (diff === 0) return "Heute";
  if (diff === -1) return "Gestern";
  return date.toLocaleDateString("de-DE", { weekday: "short", day: "2-digit", month: "2-digit" });
}

function lago(ms) {
  const min = Math.max(0, Math.round(ms / 60000));
  if (min < 1) return "gerade eben";
  if (min < 60) return `vor ${min} min`;
  const h = Math.floor(min / 60);
  if (h < 24) return `vor ${h} h ${min % 60 ? `${min % 60} min` : ""}`.trim();
  return `vor ${Math.floor(h / 24)} Tagen`;
}

function lsec(sec) {
  if (sec == null) return "";
  if (sec < 60) return `${sec} s`;
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return s ? `${m}:${String(s).padStart(2, "0")} min` : `${m} min`;
}

const LITTER_STYLE = `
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
.banner { border-radius:18px; padding:12px 16px; margin-bottom:16px; font-size:14px; font-weight:600; display:flex; gap:10px; align-items:center; }
.banner.warn { background:linear-gradient(90deg, var(--red), var(--orange)); box-shadow:0 0 24px rgba(255,84,107,.35); }
.banner.hint { background:linear-gradient(90deg, var(--orange), var(--yellow)); color:#1a1300; }
.banner.info { display:block; line-height:1.45; background:rgba(61,237,158,.12); border:1px solid rgba(61,237,158,.45); color:#fff; font-weight:500; }
.banner.info b { color:var(--green); font-weight:700; }
.hero { display:grid; gap:18px; grid-template-columns:1fr; align-items:center; }
@container (min-width: 640px) { .hero { grid-template-columns: minmax(240px, 1fr) 1fr; } }
.feeder { width:100%; max-width:340px; margin:0 auto; display:block; overflow:visible; }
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

.hero2 { display:grid; grid-template-columns:1fr; gap:18px; align-items:center; }
@container (min-width: 640px) { .hero2 { grid-template-columns:260px 1fr; } }
.box svg { width:100%; max-width:260px; display:block; margin:0 auto; }
.ctl { display:flex; flex-direction:column; gap:12px; }
.grid4 { display:grid; grid-template-columns:1fr 1fr; gap:10px; }
.grid3 { display:grid; grid-template-columns:repeat(3, 1fr); gap:10px; }
.grid3 .sec { white-space:nowrap; font-size:13px; padding:0 8px; gap:6px; }
.grid3 .sec ha-icon { --mdc-icon-size:16px; }
.danger { height:36px; border-radius:18px; border:1px dashed rgba(255,84,107,.45); background:transparent; color:rgba(255,140,155,.9);
  font:600 13px var(--txt); cursor:pointer; display:flex; align-items:center; justify-content:center; gap:8px; }
.danger ha-icon { --mdc-icon-size:16px; }
.danger.armed { background:linear-gradient(90deg, var(--red), var(--orange)); color:#fff; border:0; box-shadow:0 0 18px rgba(255,84,107,.45); }
.danger:disabled { opacity:.4; cursor:default; }
.swrow { display:flex; align-items:center; justify-content:space-between; gap:10px; padding:10px 12px; border-radius:16px; background:rgba(255,255,255,.035); font-size:14px; font-weight:600; }
.swrow .d { font-size:12px; color:var(--ter); font-weight:500; }
.strip { position:relative; height:34px; border-radius:12px; background:rgba(255,255,255,.04); margin:6px 0 14px; }
.strip i { position:absolute; top:7px; width:8px; height:20px; border-radius:4px; transform:translateX(-4px); }
.strip .nowl { position:absolute; top:0; bottom:0; width:2px; background:#FF546B; box-shadow:0 0 6px #FF546B; }
.stripax { display:flex; justify-content:space-between; font-size:10px; color:var(--ter); margin-top:-10px; margin-bottom:8px; }
.maint { display:flex; flex-direction:column; gap:14px; }
.mrow .top { display:flex; justify-content:space-between; font-size:13px; font-weight:600; margin-bottom:6px; }
.mrow .top span:last-child { font-family:var(--num); }
.meter { height:10px; border-radius:5px; background:rgba(255,255,255,.08); overflow:hidden; }
.meter b { display:block; height:100%; border-radius:5px; }
.tl { display:flex; flex-direction:column; gap:8px; }
.tl .hrow { grid-template-columns:56px 1fr; }
.tl .k { width:8px; height:8px; border-radius:4px; display:inline-block; margin-right:8px; }
.legend { display:flex; gap:14px; font-size:12px; color:var(--sec); }
.legend i { display:inline-block; width:10px; height:10px; border-radius:3px; margin-right:6px; vertical-align:-1px; }
`;

const KIND_COLOR = { besuch: "#4FDBF5", reinigung: "#B2F259", luft: "#9970FF", sonst: "rgba(255,255,255,.45)" };

class PetlibroLitterCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._boxes = null;
    this._loading = false;
    this._sig = "";
    this._fetchSig = "";
    this._fetchedAt = 0;
  }

  static getStubConfig() {
    return {};
  }

  setConfig(config) {
    this._config = config || {};
  }

  getCardSize() {
    return 10;
  }

  set hass(hass) {
    this._hass = hass;
    const keys = ["litter_status", "litter_visits_today", "litter_last_visit", "litter_last_clean", "litter_problem"];
    const fsig = JSON.stringify([
      Object.values(hass.entities || {}).filter((e) => e.platform === "petlibro_pilot").length,
      this._box ? keys.map((k) => this._st(k)?.last_changed) : null,
    ]);
    if (!this._boxes || fsig !== this._fetchSig || Date.now() - this._fetchedAt > 60000) {
      this._fetchSig = fsig;
      this._fetch();
    }
    this._render();
  }

  async _fetch() {
    if (this._loading || !this._hass) return;
    this._loading = true;
    try {
      this._boxes = await this._hass.callWS({ type: "petlibro_pilot/litter_boxes" });
      this._error = null;
      this._fetchedAt = Date.now();
    } catch (e) {
      this._error = e.message || String(e);
    }
    this._loading = false;
    this._sig = "";
    this._render();
  }

  get _box() {
    if (!this._boxes || !this._boxes.length) return null;
    const id = this._config?.device_id;
    return (id && this._boxes.find((b) => b.device_id === id)) || this._boxes[0];
  }

  _st(key) {
    const id = this._box?.entities?.[key];
    return id ? this._hass.states[id] : undefined;
  }

  _model() {
    const b = this._box;
    const status = this._st("litter_status");
    const num = (k) => {
      const v = Number(this._st(k)?.state);
      return Number.isFinite(v) ? v : null;
    };
    const ts = (k) => {
      const s = this._st(k)?.state;
      return s && !["unknown", "unavailable"].includes(s) ? new Date(s) : null;
    };
    return {
      name: b.name,
      model: b.model,
      status: status?.state || "unavailable",
      attr: status?.attributes || {},
      online: this._st("litter_online")?.state === "on",
      problem: this._st("litter_problem")?.attributes?.meldung || null,
      binFull: this._st("litter_bin_full")?.state === "on",
      visitsToday: num("litter_visits_today"),
      lastVisit: ts("litter_last_visit"),
      lastVisitAttr: this._st("litter_last_visit")?.attributes || {},
      lastClean: ts("litter_last_clean"),
      level: num("litter_level"),
      deo: this._st("litter_deodorization")?.state,
      auto: this._st("litter_auto_clean")?.state,
      maintenance: b.maintenance || {},
      timeline: b.timeline || [],
      visits: b.visits || [],
    };
  }

  _render() {
    if (!this._hass) return;
    if (!this.shadowRoot.querySelector(".root")) {
      this.shadowRoot.innerHTML = `<style>${LITTER_STYLE}</style><div class="root"><div class="body"></div></div><div class="layer"></div>`;
      this.shadowRoot.addEventListener("click", (ev) => this._onClick(ev));
    }
    const body = this.shadowRoot.querySelector(".body");
    if (this._error && !this._boxes) {
      body.innerHTML = `<div class="card">Petlibro Pilot: ${lesc(this._error)}</div>`;
      return;
    }
    if (!this._box) {
      body.innerHTML = `<div class="empty">${this._boxes ? "Kein Katzenklo gefunden." : "Lade …"}</div>`;
      return;
    }
    const m = this._model();
    const sig = JSON.stringify(m);
    if (sig === this._sig) return;
    this._sig = sig;
    body.innerHTML = `
      <div class="head">
        <div><div class="over">Petlibro · ${lesc(m.model || "Katzenklo")}</div><div class="title">${lesc(m.name)}</div></div>
        <div class="pills">${this._pills(m)}</div>
      </div>
      <div class="banners">${this._banners(m)}</div>
      <div class="grid">
        <div class="card span2">${this._hero(m)}</div>
        <div class="card">${this._today(m)}</div>
        <div class="card span2">${this._day(m)}</div>
        <div class="card">${this._maint(m)}</div>
        <div class="card span2">${this._log(m)}</div>
        <div class="card">${this._device(m)}</div>
      </div>`;
  }

  _pills(m) {
    const st = LSTATUS[m.status] || { label: "Nicht verfügbar", color: "rgba(255,255,255,.35)" };
    return `
      <span class="pill" style="color:${m.online ? "var(--green)" : "var(--red)"}"><span class="dot"></span>${m.online ? "Online" : "Offline"}</span>
      <span class="pill" style="color:${st.color}"><span class="dot"></span>${st.label}</span>
      ${m.deo ? `<span class="pill" style="color:${m.deo === "on" ? "var(--cyan)" : "var(--ter)"}"><span class="dot"></span>Geruchsneutralisierung ${m.deo === "on" ? "an" : "aus"}</span>` : ""}`;
  }

  _banners(m) {
    const out = [];
    if (m.problem) {
      const hint = m.binFull
        ? " – bitte den Abfalleimer leeren und wieder einsetzen. Ist er gar nicht voll: Beutel glatt einlegen und den Infrarot-Sensor an der Eimertür abwischen."
        : "";
      out.push(`<div class="banner warn">⚠︎ ${lesc(m.problem)}${hint}${m.status === "angehalten" ? " Das Klo hat angehalten." : ""}</div>`);
    }
    if (m.status === "arbeitet") out.push(`<div class="banner info">Arbeitet gerade <b>${lesc(m.attr.geraet_status || "")}</b></div>`);
    if (!m.online) out.push(`<div class="banner hint">Klo ist offline – Befehle kommen erst an, wenn es wieder verbunden ist.</div>`);
    return out.join("");
  }

  _hero(m) {
    const st = LSTATUS[m.status] || LSTATUS.offline;
    const col = m.problem ? "#FF546B" : st.color;
    const level = m.level ?? 0;
    const fillH = Math.max(0, Math.min(1, level / 100)) * 46;
    const disabled = !m.online ? "disabled" : "";
    const toggle = (key, state, label, sub) =>
      state == null || state === "unavailable"
        ? ""
        : `<div class="swrow"><div>${label}<div class="d">${sub}</div></div><button class="toggle ${state === "on" ? "on" : ""}" data-act="toggle" data-key="${key}" aria-label="${label}"></button></div>`;
    return `
      <div class="ctitle"><span class="l"><ha-icon icon="mdi:cat"></ha-icon>Katzenklo</span><span>${m.lastClean ? `zuletzt gereinigt ${lhm(m.lastClean)}` : ""}</span></div>
      <div class="hero2">
        <div class="box">
          <svg viewBox="0 0 260 240">
            <defs>
              <radialGradient id="dome" cx="50%" cy="30%" r="70%"><stop offset="0%" stop-color="rgba(255,255,255,.16)"/><stop offset="100%" stop-color="rgba(255,255,255,.03)"/></radialGradient>
              <clipPath id="bowl"><path d="M50,170 Q130,236 210,170 L210,150 L50,150 Z"/></clipPath>
            </defs>
            <ellipse cx="130" cy="206" rx="96" ry="14" fill="rgba(0,0,0,.35)"/>
            <path d="M40,170 Q40,40 130,36 Q220,40 220,170 Q130,236 40,170 Z" fill="url(#dome)" stroke="${col}" stroke-width="2.5" style="filter:drop-shadow(0 0 12px ${col}66)"/>
            <ellipse cx="130" cy="124" rx="46" ry="50" fill="#0b0d18" stroke="rgba(255,255,255,.16)"/>
            <g clip-path="url(#bowl)"><rect x="40" y="${196 - fillH}" width="180" height="${fillH + 40}" fill="rgba(255,204,71,.35)"/></g>
            <path d="M50,170 Q130,236 210,170" fill="none" stroke="rgba(255,255,255,.25)" stroke-width="2"/>
            <text x="130" y="118" text-anchor="middle" font-family="ui-rounded, system-ui" font-size="30" font-weight="700" fill="#fff">${m.visitsToday ?? "–"}</text>
            <text x="130" y="138" text-anchor="middle" font-size="10" font-weight="700" letter-spacing="1.2" fill="rgba(255,255,255,.55)">BESUCHE HEUTE</text>
            <rect x="96" y="210" width="68" height="18" rx="9" fill="${m.binFull ? "#FF546B" : "rgba(255,255,255,.10)"}"/>
            <text x="130" y="223" text-anchor="middle" font-size="10" font-weight="700" fill="${m.binFull ? "#fff" : "rgba(255,255,255,.6)"}">${m.binFull ? "EIMER VOLL" : "EIMER OK"}</text>
          </svg>
        </div>
        <div class="ctl">
          <button class="main" data-act="press" data-key="litter_clean" ${disabled}>Jetzt reinigen</button>
          <div class="grid3">
            <button class="sec" data-act="press" data-key="litter_leveling" ${disabled}><ha-icon icon="mdi:waves"></ha-icon>Streu ebnen</button>
            <button class="sec" data-act="press" data-key="litter_vacuum" ${disabled}><ha-icon icon="mdi:air-purifier"></ha-icon>Luftreinigung</button>
            <button class="sec" data-act="press" data-key="litter_stop" ${disabled}><ha-icon icon="mdi:stop-circle-outline"></ha-icon>Stopp</button>
          </div>
          ${toggle("litter_auto_clean", m.auto, "Automatisch reinigen", "nach jedem Toilettengang")}
          ${toggle("litter_deodorization", m.deo, "Geruchsneutralisierung", lesc(this._st("litter_deodorization")?.attributes?.modus || ""))}
          ${this._emptyButton(m)}
        </div>
      </div>`;
  }

  _emptyButton(m) {
    // Kippt die KOMPLETTE Streu aus – nur mit zweitem Tippen, nie bei vollem Eimer.
    const blocked = !m.online || m.binFull;
    const armed = !blocked && this._armUntil > Date.now();
    const label = m.binFull
      ? "Streu komplett ausleeren – gesperrt, Eimer voll"
      : armed
        ? "Wirklich ALLE Streu ausleeren? Nochmal tippen"
        : "Streu komplett ausleeren (Streuwechsel)";
    return `<button class="danger ${armed ? "armed" : ""}" data-act="empty" data-key="litter_empty" ${blocked ? "disabled" : ""}>
      <ha-icon icon="mdi:delete-alert"></ha-icon>${label}</button>`;
  }

  _today(m) {
    const last = m.lastVisit;
    const secs = m.visits
      .filter((v) => new Date(v.um) >= new Date(new Date().setHours(0, 0, 0, 0)))
      .map((v) => v.sekunden)
      .filter((v) => v != null);
    const avg = secs.length ? Math.round(secs.reduce((a, b) => a + b, 0) / secs.length) : null;
    return `
      <div class="ctitle"><span class="l"><ha-icon icon="mdi:paw"></ha-icon>Heute</span></div>
      <div class="big" style="color:var(--cyan);text-shadow:0 0 18px rgba(79,219,245,.35)">${m.visitsToday ?? "–"}</div>
      <div class="sub">Toilettengänge</div>
      <div class="kv" style="margin-top:16px">
        <div class="tile"><div class="v">${last ? lhm(last) : "–"}</div><div class="u">${last ? lesc(lago(Date.now() - last.getTime())) : "letzter Besuch"}</div></div>
        <div class="tile"><div class="v">${avg != null ? lsec(avg) : "–"}</div><div class="u">Ø Dauer</div></div>
      </div>
      ${m.lastVisitAttr.katze || m.lastVisitAttr.sekunden != null ? `<div class="tiny" style="margin-top:10px">Zuletzt: ${lesc(m.lastVisitAttr.katze || "Katze")}${m.lastVisitAttr.sekunden != null ? ` · ${lsec(m.lastVisitAttr.sekunden)}` : ""}${m.lastVisitAttr.gewicht ? ` · ${m.lastVisitAttr.gewicht} kg` : ""}</div>` : ""}`;
  }

  _day(m) {
    const strip = (offset) => {
      const start = new Date();
      start.setHours(0, 0, 0, 0);
      start.setDate(start.getDate() - offset);
      const end = start.getTime() + 86400000;
      const marks = m.timeline
        .filter((t) => t.art === "besuch" || t.art === "reinigung")
        .map((t) => ({ ...t, at: new Date(t.um).getTime() }))
        .filter((t) => t.at >= start.getTime() && t.at < end)
        .map((t) => `<i title="${lhm(new Date(t.at))} ${lesc(t.text || "")}" style="left:${((t.at - start.getTime()) / 86400000) * 100}%;background:${KIND_COLOR[t.art]};box-shadow:0 0 8px ${KIND_COLOR[t.art]}"></i>`)
        .join("");
      const now = offset === 0 ? `<div class="nowl" style="left:${((Date.now() - start.getTime()) / 86400000) * 100}%"></div>` : "";
      return `<div class="lab">${offset === 0 ? "Heute" : "Gestern"}</div><div class="strip">${marks}${now}</div>`;
    };
    const axis = `<div class="stripax">${[0, 6, 12, 18, 24].map((h) => `<span>${h}</span>`).join("")}</div>`;
    return `
      <div class="ctitle"><span class="l"><ha-icon icon="mdi:timeline-clock-outline"></ha-icon>Tagesverlauf</span>
        <span class="legend"><span><i style="background:${KIND_COLOR.besuch}"></i>Besuch</span><span><i style="background:${KIND_COLOR.reinigung}"></i>Reinigung</span></span></div>
      ${strip(0)}${axis}${strip(1)}${axis}`;
  }

  _maint(m) {
    const row = (label, pair, key) => {
      const [left, freq] = pair || [];
      if (left == null) return "";
      const total = freq && freq > 0 ? freq : Math.max(left, 1);
      const frac = Math.max(0, Math.min(1, left / total));
      const col = left <= 0 ? "var(--red)" : frac < 0.2 ? "var(--orange)" : "var(--green)";
      const reset = key ? `<button class="add" style="height:28px;margin-top:8px" data-act="press" data-key="${key}">Erledigt – zurücksetzen</button>` : "";
      return `<div class="mrow"><div class="top"><span>${label}</span><span style="color:${col}">${left <= 0 ? "fällig" : `${left} Tage`}</span></div>
        <div class="meter"><b style="width:${Math.max(4, frac * 100)}%;background:${col}"></b></div>${left <= 3 ? reset : ""}</div>`;
    };
    const mt = m.maintenance;
    const rows = [row("Reinigung", mt.cleaning, "litter_reset_cleaning"), row("Filter", mt.filter, "litter_reset_filter"), row("Matte", mt.mat)].join("");
    return `<div class="ctitle"><span class="l"><ha-icon icon="mdi:wrench-outline"></ha-icon>Wartung</span></div>
      <div class="maint">${rows || `<div class="empty">Keine Wartungsdaten.</div>`}</div>`;
  }

  _log(m) {
    const rows = m.timeline.slice(0, 14).map((t) => {
      const d = new Date(t.um);
      return `<div class="hrow"><div><div class="w">${lhm(d)}</div><div class="d">${ldayLabel(d)}</div></div>
        <div><span class="k" style="background:${KIND_COLOR[t.art]}"></span>${lesc(t.text || t.typ || "–")}</div></div>`;
    });
    return `<div class="ctitle"><span class="l"><ha-icon icon="mdi:history"></ha-icon>Protokoll</span><span>wie in der App</span></div>
      <div class="hist tl">${rows.join("") || `<div class="empty">Noch keine Einträge.</div>`}</div>`;
  }

  _device(m) {
    return `<div class="ctitle"><span class="l"><ha-icon icon="mdi:information-outline"></ha-icon>Gerät</span></div>
      <div class="kv">
        <div class="tile"><div class="v" style="color:${m.online ? "var(--green)" : "var(--red)"}">${m.online ? "Online" : "Offline"}</div><div class="u">Verbindung</div></div>
        <div class="tile"><div class="v" style="color:${m.binFull ? "var(--red)" : "var(--green)"}">${m.binFull ? "Voll" : "OK"}</div><div class="u">Abfalleimer</div></div>
        <div class="tile"><div class="v">${m.level != null && m.level > 0 ? `${m.level} %` : "–"}</div><div class="u">Streu</div></div>
        <div class="tile"><div class="v">${m.attr.tuer_offen ? "Offen" : "Zu"}</div><div class="u">Tür</div></div>
      </div>`;
  }

  async _onClick(ev) {
    const el = ev.composedPath().find((n) => n.dataset && n.dataset.act);
    if (!el || el.disabled) return;
    const id = this._box?.entities?.[el.dataset.key];
    if (!id) return;
    if (el.dataset.act === "empty") {
      if (!(this._armUntil > Date.now())) {
        this._armUntil = Date.now() + 5000;
        this._sig = "";
        this._render();
        clearTimeout(this._armTimer);
        this._armTimer = setTimeout(() => {
          this._armUntil = 0;
          this._sig = "";
          this._render();
        }, 5000);
        return;
      }
      this._armUntil = 0;
      clearTimeout(this._armTimer);
      this._sig = "";
      await this._call("button", "press", { entity_id: id }, "Streu wird komplett ausgeleert");
      this._render();
      return;
    }
    if (el.dataset.act === "press") {
      el.disabled = true;
      await this._call("button", "press", { entity_id: id }, `${el.textContent.trim() || "Befehl"} gesendet`);
      el.disabled = false;
    } else if (el.dataset.act === "toggle") {
      const on = this._hass.states[id]?.state === "on";
      await this._call("switch", on ? "turn_off" : "turn_on", { entity_id: id });
    }
  }

  async _call(domain, service, data, okText) {
    try {
      await this._hass.callService(domain, service, data);
      if (okText) this._toast(okText);
    } catch (e) {
      this._toast(e.message || String(e), true);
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
}

if (!customElements.get("petlibro-litter-card")) {
  customElements.define("petlibro-litter-card", PetlibroLitterCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "petlibro-litter-card",
    name: "Petlibro Katzenklo",
    description: "Luma Smart Litter Box: Status, Toilettengänge, Reinigung, Wartung",
    preview: false,
  });
  console.info(`%c PETLIBRO-LITTER-CARD %c ${LITTER_CARD_VERSION} `, "background:#4FDBF5;color:#000;font-weight:700", "color:#3DED9E");
}
