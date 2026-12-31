// Jerry's NYC Auction Scout. Reads data/auctions.json written by scripts/update.py. The car report is in report.js.
const pad = n => String(n).padStart(2, "0");
const now = new Date();
const today = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
const DOW = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const DOWL = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const parse = iso => { const [y, m, d] = iso.split("-").map(Number); return new Date(y, m - 1, d); };
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const get = (k, d) => { try { const v = localStorage.getItem(k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } };
const put = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {} };
const plural = (n, w, p) => `${n} ${n === 1 ? w : (p || w + "s")}`;
const shortDate = a => { const d = parse(a.date); return `${a.date === today ? "Today" : DOW[d.getDay()]} ${MON[d.getMonth()]} ${d.getDate()}`; };
const ageOf = yr => { const n = now.getFullYear() - yr; return `${n} ${n === 1 ? "yr" : "yrs"}`; };
const dayWord = a => {
  if (a.date < today) return "Sale passed";
  const n = Math.round((parse(a.date) - parse(today)) / 864e5);
  return n === 0 ? "Today" : n === 1 ? "Tomorrow" : `In ${n} days`;
};

const ICON = {
  star: '<svg viewBox="0 0 24 24"><path d="M12 3.5l2.6 5.4 5.9.8-4.3 4.1 1 5.8L12 16.9l-5.2 2.7 1-5.8-4.3-4.1 5.9-.8z" stroke-linejoin="round"/></svg>',
  pin: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 21s-7-6.2-7-11.5A7 7 0 0 1 19 9.5C19 14.8 12 21 12 21z"/><circle cx="12" cy="9.5" r="2.5"/></svg>',
  doc: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M7 3h7l5 5v13H7z"/><path d="M14 3v5h5M10 13h6M10 17h6"/></svg>',
  lock: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/></svg>',
  check: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>',
  cal: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="4" y="5" width="16" height="15" rx="2"/><path d="M4 10h16M9 3v4M15 3v4"/></svg>',
  x: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"/></svg>',
  left: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M14.5 5.5L8 12l6.5 6.5"/></svg>',
  right: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M9.5 5.5L16 12l-6.5 6.5"/></svg>',
  share: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 15V4M8 7.5L12 3.5l4 4M6 12v7h12v-7"/></svg>',
  gavel: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M10 5l6 6M7.5 7.5l6 6M9 4l-3.5 3.5M17 12l-3.5 3.5M11.5 11.5L4 19M13 20h8"/></svg>',
  find: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="11" cy="11" r="6.5"/><path d="M16 16l4.5 4.5"/></svg>',
  want: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3"/><path d="M12 2v4M12 18v4M2 12h4M18 12h4"/></svg>',
  tag: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"><path d="M4 4h8l8.5 8.5-8 8L4 12z"/><circle cx="8.5" cy="8.5" r="1.3"/></svg>',
};

let DATA = { auctions: [] };
const st = { view: "sale", q: "", sort: "n", filter: "all", body: "all", where: "all", sq: "", boro: get("boro", "Bronx"), auc: null, want: null };
const usd = n => "$" + n.toLocaleString("en-US");
let saved = get("notes", {});            // stars, notes, max bids and lien check numbers, on this phone only
let wanted = get("wanted", []);          // cars Jerry is hunting for, kept as saved searches
if (!Array.isArray(wanted)) wanted = [];
const modes = get("modes", {});          // List or Cards, remembered per view
const modeOf = () => modes[st.view] || "list";
let BY = new Map();                      // lot key to { a, c }
let newSales = new Set(), newWant = new Set(), wantVisited = false, offline = false;
const LIST = { items: [], i: 0, grouped: false };

// Stars and notes follow the car: they are keyed by VIN, so a car that goes unsold and comes back on a later list
// keeps them. Lots without a full VIN fall back to sale id plus lot number.
const VIN_RX = /^[A-HJ-NPR-Z0-9]{17}$/;
const lotKey = (a, c) => `${a.id}-${c.n}`;
const noteKey = (a, c) => VIN_RX.test(c.vin || "") ? "v:" + c.vin : lotKey(a, c);
const rec = (a, c) => saved[noteKey(a, c)] || {};
const recW = (a, c) => saved[noteKey(a, c)] || (saved[noteKey(a, c)] = {});
const isFav = (a, c) => !!rec(a, c).s;
const isMine = (a, c) => isFav(a, c) || money(rec(a, c).m) != null;      // My cars: starred, or with a max bid
function toggleStar(a, c) { const o = recW(a, c); o.s = !o.s; put("notes", saved); keep(); renderTabs(wantHits()); }
let asked = false;
function keep() {                        // ask the browser not to clear this site's storage, once there is something to lose
  if (asked || !navigator.storage || !navigator.storage.persist) return;
  asked = true; navigator.storage.persist().catch(() => {});
}

// Search and Wanted share one matcher: every word must hit. 2019+ means that year or newer. Punctuation is optional,
// so crv finds CR-V and f150 finds F-150. Wanted looks at year, make, model, trim and body only; search also looks at
// lot number, VIN, plate and lienholder.
const sq = s => String(s ?? "").toLowerCase().replace(/[^a-z0-9]+/g, "");
function matcher(text, wide) {
  const fs = text.toLowerCase().trim().split(/\s+/).filter(Boolean).map(t => {
    let m;
    if ((m = t.match(/^((?:19|20)\d\d)\+$/))) return c => c._y >= +m[1];
    if ((m = t.match(/^((?:19|20)\d\d)-((?:19|20)\d\d)$/))) return c => c._y >= +m[1] && c._y <= +m[2];
    const s = sq(t);
    return c => { const h = wide ? c._h : c._w; return h.includes(t) || (!!s && h.includes(s)); };
  });
  return c => fs.every(f => f(c));
}

function prep() {
  BY = new Map();
  const first = {};                      // earliest sale date each VIN is listed on
  for (const a of DATA.auctions) for (const c of a.cars) {
    BY.set(lotKey(a, c), { a, c });
    const core = [c.year || c.listYear, c.make, c.model, c.trim, c.body, c.listMake];
    c._w = core.join(" ").toLowerCase() + " " + core.map(sq).join(" ");
    c._h = c._w + " " + [c.n, c.vin, c.plate, c.lien].join(" ").toLowerCase();
    c._y = c.year || c.listYear || 0;
    c._gap = gapOf(a, c);
    if (VIN_RX.test(c.vin || "")) {
      c._re = first[c.vin] != null && first[c.vin] < a.date && first[c.vin] < today;   // same VIN was on the list of a sale that already took place
      if (first[c.vin] == null) first[c.vin] = a.date;
    }
  }
}

// Move notes saved under sale id plus lot number to the car's VIN. Old entries stay, marked as moved.
function migrate() {
  let ch = false;
  for (const a of DATA.auctions) for (const c of a.cars) {
    const k = noteKey(a, c), old = saved[lotKey(a, c)];
    if (k === lotKey(a, c) || !old || old._m) continue;
    const o = saved[k] || (saved[k] = {});
    if (old.s) o.s = true;
    if (old.t && !(o.t || "").includes(old.t)) o.t = o.t ? `${o.t} / ${old.t}` : old.t;
    for (const f of ["v", "b", "x"]) if (old[f] && !o[f]) o[f] = old[f];
    old._m = 1; ch = true;
  }
  for (const o of Object.values(saved)) if (o && o.b && !o.m) { o.m = o.b; ch = true; }   // "Your bid" became the max bid
  if (ch) put("notes", saved);
}

// upcoming lots that match a car on the Wanted list
function wantHits(only) {
  const fs = wanted.filter(t => !only || t === only).map(t => matcher(t, false)), out = [];
  if (!fs.length) return out;
  for (const a of DATA.auctions) {
    if (a.date < today) continue;
    for (const c of a.cars) if (fs.some(f => f(c))) out.push({ a, c });
  }
  return out;
}
function seenWant(hits) {
  const ws = new Set(get("wantSeen", []).filter(k => BY.has(k)));
  for (const x of hits) ws.add(lotKey(x.a, x.c));
  put("wantSeen", [...ws]);
}
function addWant(t) {
  t = String(t || "").trim().toLowerCase().replace(/\s+/g, " ");
  if (t.length < 2 || wanted.includes(t)) return;
  wanted.push(t); put("wanted", wanted); keep();
  seenWant(wantHits(t));                 // on screen right now, so not new on the next visit
}

// What changed since the last visit: lists this phone has not seen, and Wanted matches it has not shown.
function news() {
  const ids = DATA.auctions.map(a => a.id), seen = get("seenSales", null);
  newSales = new Set(seen ? DATA.auctions.filter(a => a.date >= today && !seen.includes(a.id)).map(a => a.id) : []);
  put("seenSales", ids.filter(id => !newSales.has(id)));
  const ws = new Set(get("wantSeen", []));
  newWant = new Set(wantHits().map(x => lotKey(x.a, x.c)).filter(k => !ws.has(k)));
}
function sawSales(ids) {
  let ch = false;
  for (const id of ids) ch = newSales.delete(id) || ch;
  if (ch) put("seenSales", DATA.auctions.map(a => a.id).filter(id => !newSales.has(id)));
}

function seg(el, items, cur, pick, html) {
  el.innerHTML = "";
  for (const it of items) {
    const b = document.createElement("button");
    b.type = "button";
    b.setAttribute("aria-pressed", String(it.v === cur));
    if (it.cls) b.className = it.cls;
    if (it.aria) b.setAttribute("aria-label", it.aria);
    b.innerHTML = html ? it.html : esc(it.label);
    b.onclick = () => pick(it.v);
    el.appendChild(b);
  }
}

function saleList() { return DATA.auctions.filter(a => a.borough === st.boro); }
function currentSale() { return DATA.auctions.find(a => a.id === st.auc); }
function mineCount() { let n = 0; for (const a of DATA.auctions) if (a.date >= today) for (const c of a.cars) if (isMine(a, c)) n++; return n; }

// Worth a look: no lien listed, a real odometer on file, no warning in any record checked, and similar cars sold here
// for less than the low end of book value even at the high end. The gap is how much less.
function gapOf(a, c) {
  if (a.date < today || c.lien || c.gone || !c.est || !c.val || !c.mi || c.odd || c.fail || c.hire || ((c.history || {}).flags || []).length || (c.flags || []).length) return 0;
  return Math.max(0, round100(c.val.p25) - c.est[2]);
}
const picksOf = P => P.filter(x => x.c._gap >= 1000).sort((p, q) => q.c._gap - p.c._gap);
function setView(v) { st.view = v; st.want = null; resetFilters(); render(true); }
function goSale(id) {
  const A = DATA.auctions.find(a => a.id === id);
  if (!A) return;
  st.boro = A.borough; st.auc = A.id; st.view = "sale"; st.q = ""; $("q").value = "";
  resetFilters(); sawSales([id]); render(true);
}

function renderHeader() {
  const on = st.view === "sale";
  $("saleHead").hidden = !on;
  $("pageHead").hidden = on;
  if (!on) {
    const [t, s] = { all: ["Search every sale", "Every upcoming car in every borough"], want: ["Wanted", "The cars you are hunting for, on any list"],
      mine: ["My cars", "Starred or with a max bid, in the order they sell"], sold: ["Sold prices", "What cars really went for at these auctions"] }[st.view];
    $("pageHead").innerHTML = `<h2>${t}</h2><p>${s}</p>`;
    return;
  }
  const boros = [...new Set(DATA.auctions.map(a => a.borough))].sort((a, b) => (a !== "Bronx") - (b !== "Bronx") || a.localeCompare(b));
  seg($("boro"), boros.map(b => ({ v: b, label: b })), st.boro, v => {
    st.boro = v; st.auc = null; resetFilters(); put("boro", v); render(true);
  });
  const list = saleList();
  if (!st.auc || !list.some(a => a.id === st.auc)) st.auc = (list.find(a => a.date >= today) || list[list.length - 1]).id;
  const A = currentSale(), d = parse(A.date);
  seg($("auc"), list.map(a => {
    const d = parse(a.date);
    return { v: a.id, cls: (a.date < today ? "past" : "") + (newSales.has(a.id) ? " new" : ""), aria: `${shortDate(a)}, ${a.cars.length} lots`, html:
      `<span class="dw">${a.date === today ? "Today" : DOW[d.getDay()]}</span><span class="dn">${d.getDate()}</span><span class="dl">${MON[d.getMonth()]}, ${a.cars.length}</span>` };
  }), st.auc, v => { st.auc = v; resetFilters(); sawSales([v]); render(true); }, true);
  $("saleWhen").textContent = `${DOWL[d.getDay()]} ${MON[d.getMonth()]} ${d.getDate()}${A.time ? " at " + A.time : ""}`;
  $("saleWhere").textContent = A.location || "";
  const clear = A.cars.filter(c => !c.lien).length, gone = A.cars.filter(c => c.gone).length, acts = [];
  if (A.location) acts.push(`<a class="btn btn-light" target="_blank" rel="noopener" href="https://www.google.com/maps/dir/?api=1&destination=${encodeURIComponent(A.location)}">${ICON.pin}Directions</a>`);
  if (A.date >= today) acts.push(`<a class="btn btn-ghost" href="data/cal/${esc(A.id)}.ics">${ICON.cal}Calendar</a>`);
  if (A.pdf) acts.push(`<a class="btn btn-ghost" target="_blank" rel="noopener" href="${esc(A.pdf)}">${ICON.doc}City list</a>`);
  $("saleActs").innerHTML = acts.join("");
  $("tally").innerHTML = `<span class="day">${dayWord(A)}</span><span><b>${A.cars.length}</b> lots</span><span class="ok"><b>${clear}</b> no lien</span>${gone ? `<span><b>${gone}</b> owner paid</span>` : ""}
    ${A.wx && A.date >= today ? `<span class="wx"><b>${A.wx.t}°</b> ${esc(A.wx.s)}${A.wx.p >= 20 ? `, ${A.wx.p}% rain or snow` : ""} at start</span>` : ""}`;
  const rail = $("auc"), sel = rail.querySelector('[aria-pressed="true"]');
  if (sel && (sel.offsetLeft + sel.offsetWidth > rail.scrollLeft + rail.clientWidth || sel.offsetLeft < rail.scrollLeft)) rail.scrollLeft = sel.offsetLeft - 16;
}

// The strip above a list: how a past sale went, or the cars worth a look first.
function renderTop(P) {
  const el = $("top"), A = currentSale();
  el.innerHTML = "";
  if (st.q.trim() || st.filter !== "all" || st.body !== "all" || st.where !== "all" || !["sale", "all"].includes(st.view)) return;
  if (st.view === "sale" && A.date < today) {
    const sold = A.cars.filter(c => c.sold > 0).map(c => c.sold), un = A.cars.filter(c => c.sold === 0).length;
    el.innerHTML = `<div class="panel"><h3>How this sale went</h3>${sold.length ? `<div class="stats"><div><b>${sold.length}</b><span>prices posted</span></div><div><b>${usd(nice50(quant(sold, .5)))}</b><span>middle price</span></div><div><b>${usd(Math.max(...sold))}</b><span>highest</span></div></div>` : ""}
      <p class="why">${sold.length ? `${un ? `${un} more sold with no price posted yet. ` : ""}Prices are the gross amounts in the city's file.` : "The city posts prices about a week after the sale. They show up here on their own."}</p></div>`;
    return;
  }
  const ps = picksOf(P).slice(0, 10);
  if (ps.length < 2) return;
  el.innerHTML = `<div class="picks"><h3>Worth a look first</h3><p class="why">No lien listed, real miles on file, no warning in the records checked. Ranked by how far similar sales here fell under book value.</p>
    <div class="rail">${ps.map(({ a, c }) => `<button type="button" class="pick" data-open="${esc(lotKey(a, c))}">
      <span class="pimg">${c.photo ? `<img src="${esc(c.photo.img)}" alt="" loading="lazy" decoding="async">` : `<img class="noimg" src="assets/emblem-128.webp" alt="">`}<span class="rlot">${c.n}</span></span>
      <span class="pt1">${carName(c)}</span><span class="r2">${st.view === "all" ? `${esc(a.borough)} ${shortDate(a)}` : `${kmi(c)}${c.color ? " · " + c.color : ""}`}</span>
      <span class="rp">${priceBits(c)}</span></button>`).join("")}</div></div>`;
}
const nice50 = n => Math.round(n / 50) * 50;
const range = e => `${usd(e[0])} to ${usd(e[2])}`;
const kmi = c => `${c.mi >= 1000 ? Math.round(c.mi / 1000) + "k" : c.mi} mi${+c.miAt.slice(0, 4) < now.getFullYear() ? ` in ${c.miAt.slice(0, 4)}` : ""}`;

// Every sale day side by side, to decide which one is worth the day off.
function openDays() {
  const up = DATA.auctions.filter(a => a.date >= today), want = wantHits();
  openSheet("Compare sale days", `<p class="why">Tap a day to open its list. Worth a look means no lien listed, real miles on file, no warning in the records checked, and similar cars sold well under book value.</p>
    <div class="days">${up.map(a => {
      const w = want.filter(x => x.a === a).length, m = a.cars.filter(c => isMine(a, c)).length, p = a.cars.filter(c => c._gap >= 1000).length;
      return `<button type="button" class="dayrow" data-go="${esc(a.id)}"><span class="d1"><b>${shortDate(a)}</b><span>${esc(a.borough)}${a.time ? ", " + esc(a.time) : ""}</span>${a.wx ? `<span class="why">${a.wx.t}° ${esc(a.wx.s)}</span>` : ""}</span>
        <span class="d2"><span><b>${a.cars.length}</b>lots</span><span><b>${a.cars.filter(c => !c.lien).length}</b>no lien</span><span><b>${p}</b>worth a look</span><span class="${w ? "hit" : ""}"><b>${w}</b>wanted</span><span class="${m ? "hit" : ""}"><b>${m}</b>mine</span></span></button>`;
    }).join("")}</div>`);
}

// Calendar feeds a phone can subscribe to, written by scripts/calfeed.py on every update.
function renderCalSubs() {
  const base = `webcal://${location.host}${location.pathname.replace(/[^/]*$/, "")}data/cal/`;
  const boros = [...new Set(DATA.auctions.map(a => a.borough))].sort((a, b) => (a !== "Bronx") - (b !== "Bronx") || a.localeCompare(b));
  $("calsubs").innerHTML = [["Every borough", "all"], ...boros.map(b => [b, sq(b)])]
    .map(([label, f]) => `<a class="btn btn-ghost" href="${esc(base + f)}.ics">${ICON.cal}${esc(label)}</a>`).join("");
}

function resetFilters() { st.filter = "all"; st.body = "all"; st.where = "all"; }

function renderTabs(W) {
  const dot = v => v === "sale" ? newSales.size : v === "want" ? newWant.size && !wantVisited : 0, mine = mineCount();
  seg($("tabs"), [["sale", "Sales", "gavel"], ["all", "Search", "find"], ["want", "Wanted", "want"], ["mine", "My cars", "star"], ["sold", "Prices", "tag"]]
    .map(([v, t, i]) => ({ v, html: `<span class="ti">${ICON[i]}${dot(v) ? '<i class="dot"></i>' : ""}</span><span>${t}${v === "want" && W.length ? ` <b>${W.length}</b>` : v === "mine" && mine ? ` <b>${mine}</b>` : ""}</span>` })), st.view, setView, true);
  $("sort").querySelector('option[value="n"]').textContent = st.view === "sale" ? "Lot order" : "Sale date";
}

// all lots the current view covers, as {a, c}
function pool() {
  if (st.view === "sale") { const A = currentSale(); return A.cars.map(c => ({ a: A, c })); }
  if (st.view === "want") return wantHits(st.want);
  const out = [];
  for (const a of DATA.auctions) {
    if (st.view === "all" && a.date < today) continue;
    for (const c of a.cars) if (st.view === "all" || isMine(a, c)) out.push({ a, c });
  }
  return out;
}

const FILTERS = {
  clear: x => !x.c.lien, lien: x => !!x.c.lien, hist: x => hasHist(x.c), nolease: x => !isLease(x.c), star: x => isMine(x.a, x.c), again: x => x.c._re,
  look: x => x.c._gap >= 1000, u1: x => !!x.c.est && x.c.est[1] < 1000, u3: x => !!x.c.est && x.c.est[1] < 3000, low: x => x.c.mi > 0 && x.c.mi < 100000, here: x => !x.c.gone,
};
function renderChips(P) {
  const el = $("chips");
  el.innerHTML = "";
  const add = (label, n, on, fn) => {
    const b = document.createElement("button");
    b.type = "button"; b.setAttribute("aria-pressed", String(on));
    b.innerHTML = `${esc(label)}${n != null ? `<b>${n}</b>` : ""}`;
    b.onclick = fn; el.appendChild(b);
  };
  const flip = f => () => { st.filter = st.filter === f ? "all" : f; render(); };
  const sep = () => { const s = document.createElement("span"); s.className = "sep"; el.appendChild(s); };
  add("No lien", P.filter(x => !x.c.lien).length, st.filter === "clear", flip("clear"));
  if (st.view === "sale") { const n = P.filter(x => isMine(x.a, x.c)).length; if (n) add("My cars", n, st.filter === "star", flip("star")); }
  for (const [id, label] of [["look", "Worth a look"], ["u1", "Sells under $1,000"], ["u3", "Sells under $3,000"], ["low", "Under 100k miles"]]) {
    const n = P.filter(x => FILTERS[id](x)).length;
    if (n) add(label, n, st.filter === id, flip(id));
  }
  add("Has lien", P.filter(x => x.c.lien).length, st.filter === "lien", flip("lien"));
  const nl = P.filter(x => !isLease(x.c)).length;
  if (nl < P.length) add("No lease", nl, st.filter === "nolease", flip("nolease"));
  const nh = P.filter(x => hasHist(x.c)).length;
  if (nh) add("History found", nh, st.filter === "hist", flip("hist"));
  const nr = P.filter(x => x.c._re).length;
  if (nr) add("Listed before", nr, st.filter === "again", flip("again"));
  const ng = P.filter(x => x.c.gone).length;
  if (ng) add("Hide owner paid", P.length - ng, st.filter === "here", flip("here"));
  if (st.view !== "sale") {
    const boros = Object.entries(P.reduce((m, x) => (m[x.a.borough] = (m[x.a.borough] || 0) + 1, m), {}));
    if (boros.length > 1) {
      sep();
      for (const [b, n] of boros.sort((p, q) => (p[0] !== "Bronx") - (q[0] !== "Bronx") || q[1] - p[1]))
        add(b, n, st.where === b, () => { st.where = st.where === b ? "all" : b; render(); });
    }
  }
  const bodies = Object.entries(P.reduce((m, x) => (x.c.body && (m[x.c.body] = (m[x.c.body] || 0) + 1), m), {})).sort((p, q) => q[1] - p[1]);
  if (bodies.length) sep();
  for (const [b, n] of bodies) add(b, n, st.body === b, () => { st.body = st.body === b ? "all" : b; render(); });
}

function starsHTML(n) {
  return `<span class="stars" aria-label="${n} of 5 stars">${"★".repeat(n)}<span class="off">${"★".repeat(5 - n)}</span></span>`;
}
// Vehicle history: past listings of this exact VIN found by scripts/history.py during the update run
const fmtD = iso => { const d = parse(iso); return `${MON[d.getMonth()]} ${d.getDate()}, ${d.getFullYear()}`; };
const HIST = {
  found: "History found", none: "No records found", partial: "No records found, some sources down",
  unavailable: "Sources unavailable", unchecked: "Not checked",
};
const hasHist = c => (c.history || {}).st === "found";

function histChip(h) {
  const bad = (h.flags || []).filter(f => f.lvl === "bad").length, n = (h.flags || []).length;
  const cls = h.st !== "found" ? "" : bad ? " bad" : " warn";
  return `<span class="hchip${cls}">${HIST[h.st] || "Not checked"}${h.st === "found" && n ? `, ${plural(n, "alert")}` : ""}</span>`;
}

function evHTML(e) {
  const d = e.dates || [];
  const when = !d.length ? "Listing date unknown"
    : d.length > 3 ? `Listed ${d.length} times, ${fmtD(d[0])} to ${fmtD(d[d.length - 1])}` : `Listed ${d.map(fmtD).join(", ")}`;
  const at = [e.auction && `${e.auction}${e.lot ? " lot " + e.lot : ""}`, e.where].filter(Boolean).join(", ");
  const facts = [
    e.miles === 0 ? "Mileage listed as 0 (treated as unknown)" : e.miles ? `${e.miles.toLocaleString("en-US")} miles` : "",
    e.doc ? `Title document: ${e.doc}` : "", ...(e.damage || []).map(x => `Damage: ${x}`), ...(e.notes || []),
    e.cond ? `${e.cond} (as listed)` : "", e.keys ? `Keys: ${e.keys}` : "", e.grade ? `Condition grade ${e.grade}` : "",
    e.status || "", e.bid ? `Bid shown $${e.bid.toLocaleString("en-US")}, not a confirmed sale price` : "",
  ].filter(Boolean);
  const name = { americamotors: "AmericaMotors", autousa: "autousa.pro" }[e.src] || e.src;
  return `<div class="hev">
    <div class="when">${esc(when)}</div>${at ? `<div class="at">${esc(at)}</div>` : ""}
    ${facts.length ? `<ul>${facts.map(f => `<li>${esc(f)}</li>`).join("")}</ul>` : ""}
    <div class="hbtns"><a href="${esc(e.url)}" target="_blank" rel="noopener">Listing on ${esc(name)}</a>${e.photos ? `<a href="${esc(e.photos)}" target="_blank" rel="noopener">Photos</a>` : ""}</div>
    <div class="seen">From ${esc(name)}, first seen by this site ${fmtD(e.seen)}.${e.gone ? ` No longer on the source as of ${fmtD(e.gone)}, saved copy shown.` : ""}${e.photos ? " Photos stay on the source site." : ""}</div>
  </div>`;
}

function histHTML(c) {
  const h = c.history || { st: "unchecked" };
  const flags = (h.flags || []).map(f => `<li class="${esc(f.lvl)}">${esc(f.t)}</li>`).join("");
  const srcTxt = s => s.st === "found" ? "Record found" : s.st === "none" ? "No match"
    : `Unavailable${s.fail ? ` (${s.fail.err})` : ""}`;
  const srcs = (h.src || []).map(s => `<li><b>${esc(s.n)}</b>: ${esc(srcTxt(s))}. Checked ${fmtD(s.at)}.${s.fail && s.st !== "error" ? ` Last try ${fmtD(s.fail.at)} failed (${esc(s.fail.err)}).` : ""}</li>`).join("");
  // BidHistory's terms do not allow copying its data, so only its link is shown
  const linkOnly = (h.src || []).filter(s => s.id === "bidhistory" && s.st === "found" && s.url).map(s => `<div class="hev">
    <div class="when">Record on ${esc(s.n)}</div><div class="seen">Its terms do not allow copying the details here. Open it to see dates, mileage, damage and any sale price.</div>
    <div class="hbtns"><a href="${esc(s.url)}" target="_blank" rel="noopener">Open ${esc(s.n)} record</a></div></div>`).join("");
  const msg = {
    found: "Past listings from other sites, matched on the full VIN. They show the car as it was then, not today.",
    none: "No matching records in the sources checked. That is not a clean history: most cars never pass through these sites, and sellers can pay some sites to remove listings.",
    partial: "No matching records in the sources that answered. Not a clean history, and some sources could not be checked.",
    unavailable: "The history sources could not be reached on the last try. Nothing is known yet.",
    unchecked: h.novin ? "No valid VIN on the city list, so no exact VIN search is possible." : "Not checked yet. Upcoming sales are checked soonest first.",
  }[h.st] || "Not checked yet.";
  const manual = c.vin && c.vin.length === 17 && !h.novin ? `<div class="hman"><div class="k">Search yourself, free</div><div class="links">
      <a href="https://www.google.com/search?q=site%3Abid.cars+${esc(c.vin)}" target="_blank" rel="noopener">Bid.Cars via Google</a>
      <a href="https://vehicles.autousa.pro/search/?vin=${esc(c.vin)}" target="_blank" rel="noopener">autousa.pro</a>
      <a href="https://www.google.com/search?q=%22${esc(c.vin)}%22" target="_blank" rel="noopener">Google</a>
      <a href="https://www.nicb.org/vincheck" target="_blank" rel="noopener">NICB</a></div></div>` : "";
  return `<div class="hin"><div>${histChip(h)}</div>
    ${flags ? `<ul class="hflags">${flags}</ul>` : ""}
    <p class="hnote">${esc(msg)}</p>
    ${(h.ev || []).map(evHTML).join("")}${linkOnly}
    ${srcs ? `<ul class="hsrc">${srcs}</ul>` : ""}
    ${manual}</div>`;
}
// Value. Book value: the median NADA or Kelley Blue Book value lenders recorded on used cars of this make, model and
// year financed in the last 12 months (SEC loan filings, scripts/balances.py). Miles today are estimated from the latest
// dated reading (state inspection or past listing) plus 10,000 to 20,000 a year, or from age alone.
const round1k = n => Math.round(n / 1000) * 1000;
const round100 = n => Math.round(n / 100) * 100;
const fmtN = n => n.toLocaleString("en-US");
const ymLabel = ym => `${MON[+ym.slice(5, 7) - 1]} ${ym.slice(0, 4)}`;
function milesEst(c) {
  const ev = ((c.history || {}).ev || []).filter(e => e.miles > 0);
  const dated = ev.filter(e => (e.dates || []).length)
    .map(e => ({ miles: e.miles, date: e.dates[e.dates.length - 1] }))
    .concat(c.mi && !c.odd ? [{ miles: c.mi, date: c.miAt }] : []).sort((p, q) => (p.date < q.date ? 1 : -1))[0];
  if (dated) {
    const yrs = Math.max(0, (now - parse(dated.date)) / 3.156e10);
    return { lo: round1k(dated.miles + yrs * 10000), hi: round1k(dated.miles + yrs * 20000),
      why: `${fmtN(dated.miles)} recorded ${fmtD(dated.date)}, plus 10,000 to 20,000 a year since` };
  }
  const yr = c.year || c.listYear;
  if (!yr) return null;
  const age = Math.max(1, now.getFullYear() - yr), seen = Math.max(0, ...ev.map(e => e.miles));
  return { lo: Math.max(age * 10000, seen), hi: Math.max(age * 20000, seen),
    why: `${plural(age, "year")} at 10,000 to 20,000 a year${seen > age * 10000 ? `, and at least the ${fmtN(seen)} on a past listing` : ""}` };
}
const kbbSlug = s => s.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
function kbbURL(c, miles) {
  if (!c.model || !c.year) return null;
  let m = c.model.toLowerCase();
  if (c.make === "BMW" && /^\d\d\d/.test(m)) m = m[0] + " series";                        // 330i is the 3 Series
  m = m.replace(/^([a-z]{2,})-class$/, "$1").replace(/^f-(\d{3})$/, "f$1");                  // GLE-Class is gle, F-150 is f150
  if (/^(silverado|sierra)$/.test(m) && /1500/.test(c.trim || "")) m += " 1500";
  return `https://www.kbb.com/${kbbSlug(c.make)}/${kbbSlug(m)}/${c.year}/styles/?intent=trade-in-sell&mileage=${miles}`;
}
// Lien heads up. The payoff is private, so the card explains the risk and does the underwater math with Jerry's numbers.
// Lease names checked Oct 2026: Toyota Lease Trust, Honda Lease Trust and its trustee HVT Inc, Hyundai Lease Titling
// Trust, Nissan Infiniti LT, VW Credit Leasing, Ford Credit's CAB East, CAB West and HTD Leasing, Chrysler Capital's
// CCAP Auto Lease. Each is the owner of record of a leased car, not a lender.
const LIEN_KIND = [
  [/\bLEASE\b|\bLEASING\b|TITLING TRUST|\bHVT\b|\bCAB (?:EAST|WEST)\b|NISSAN.?INFINITI LT/i, "Lease company",
   "A leased car is owned by the leasing company, not by the person it was seized from. Treat it as likely to be taken back. Its payoff is the lease buyout: the remaining payments plus the residual value set when the lease was signed."],
  [/TITLE ?LOANS?\b|TITLEMAX/i, "Title loan", "A title loan company holds this lien. The loan is secured by this car's title."],
  [/AUTO SALES|MOTOR CARS|AUTO GROUP|AUTO MALL|CHRYSLER LLC|\bMOTORS? (?:INC|LLC)\b/i, "Dealer loan",
   "A car dealer holds this lien, so the dealer itself financed the car."],
];
const lienKind = name => LIEN_KIND.find(([rx]) => rx.test((name || "").split("/")[0]));   // the first name is the main lienholder
const isLease = c => !!c.lien && (lienKind(c.lien) || [])[1] === "Lease company";
const money = s => {
  const m = String(s || "").replace(/[$,\s]/g, "").match(/^(\d+(?:\.\d+)?)(k)?$/i);
  return m ? Math.round(parseFloat(m[1]) * (m[2] ? 1000 : 1)) : null;
};
function lienMath(o, bal, base) {
  const v = money(o.v) ?? base, b = money(o.m), x = money(o.x) || 0;
  if (v == null || b == null) return "Enter the car's value and your max bid to see the most the lien can be before you lose money.";
  const room = v - b - x;
  if (room <= 0) return `Underwater before any lien: ${usd(b + x)} in for a ${usd(v)} car.`;
  const at = (amt, label) => room - amt >= 0 ? `At ${label} of ${usd(amt)} you come out ${usd(room - amt)} ahead.`
    : `At ${label} of ${usd(amt)} you are ${usd(amt - room)} underwater.`;
  const typ = bal && bal.p50 ? ` ${at(bal.p50, "the typical balance")} ${at(bal.p75, "a high balance")}` : "";
  return `It only works if the payoff is under ${usd(room)}.${typ} If the lender repossesses instead, you lose ${usd(b + x)}.`;
}
const monthYear = iso => { const d = parse(iso); return `${MON[d.getMonth()]} ${d.getFullYear()}`; };

// What public loans like this one still owe: SEC loan level filings, same lender, make, model and year. No VINs in
// that data, so it is never this car's payoff.
function balHTML(c, k) {
  if (k && k[1] === "Lease company") return "";
  const b = c.bal;
  if (!b) return `<p class="bal none">No public loan data for this lender, model and year. Lenders that sell loans privately, like Westlake, Credit Acceptance and Lendbuzz, file nothing.</p>`;
  const what = `${c.year} ${esc(c.make)} ${esc(c.model)}`;
  return `<div class="bal"><div class="k">What similar loans still owe, SEC filings ${b.asOf ? monthYear(b.asOf) : ""}</div>
    <p><b>${usd(b.p25)} to ${usd(b.p75)}</b> for the middle half of ${fmtN(b.n)} public ${esc(b.fam)} loans on a ${what}. Median ${usd(b.p50)}${b.pay ? `, about ${usd(b.pay)} a month` : ""}${b.left ? ` with ${b.left} months left` : ""}.</p>
    ${b.ny ? `<p>New York loans only: ${fmtN(b.ny.n)}, median ${usd(b.ny.p50)} (${usd(b.ny.p25)} to ${usd(b.ny.p75)}).</p>` : ""}
    <p class="why">Typical for this lender, model and year, not this car's payoff: the public data has no VINs. Filed as ${esc(b.name)}.</p></div>`;
}

const carName = c => c.model ? `${c.year} ${esc(c.make)} ${esc(c.model)}` : `${esc(c.listYear || "")} ${esc(c.listMake || "Vehicle")}`;

// One sale's header in a list that covers several sales: tap to open the sale, or put it on the calendar.
function groupHTML(a, n) {
  const mine = st.view === "mine", what = st.view === "want" ? plural(n, "match", "matches") : plural(n, mine ? "car" : "lot");
  let run = "";
  if (mine) {                            // the money for the day: win one, or win them all
    const bids = LIST.items.filter(x => !x.g && x.a === a && !x.c.gone).map(x => ({ b: money(rec(x.a, x.c).m), r: rec(x.a, x.c).r })), open = bids.filter(x => x.b != null && x.r !== "l");
    if (a.date >= today) run = open.length ? `<div class="run"><span>Cash for the top one <b>${usd(cash(Math.max(...open.map(x => x.b))))}</b></span>${open.length > 1 ? `<span>To win all ${open.length} <b>${usd(open.reduce((s, x) => s + cash(x.b), 0))}</b></span>` : ""}<button type="button" data-guide="gDay">What to bring</button></div>`
      : `<div class="run"><span>Set a max bid on each car to see the cash to bring.</span><button type="button" data-guide="gDay">What to bring</button></div>`;
  }
  return `<div class="grp${a.date < today ? " past" : ""}">
    <button type="button" class="grp-go" data-go="${esc(a.id)}">
      <span class="g1"><b>${esc(a.borough)}</b> ${shortDate(a)}${a.time ? ", " + esc(a.time) : ""}${newSales.has(a.id) ? ' <i class="tag new">New list</i>' : ""}</span>
      <span class="g2">${dayWord(a)}, ${what}${a.wx && a.date >= today ? `, ${a.wx.t}° ${esc(a.wx.s)}` : ""}</span></button>
    ${a.date >= today ? `<a class="grp-cal" href="data/cal/${esc(a.id)}.ics" aria-label="Add ${esc(a.borough)} ${shortDate(a)} to calendar">${ICON.cal}</a>` : ""}
  </div>${run}`;
}

const tagsOf = (a, c) => {
  const h = c.history || {}, bad = (h.flags || []).some(f => f.lvl === "bad"), oc = outcome(a, c), o = rec(a, c);
  return [
    o.r === "w" ? `<span class="tag new">You won</span>` : "",
    oc && oc[0] ? `<span class="tag ${oc[0] === "gone" ? "warn" : "sold"}">${esc(oc[0] === "gone" ? (c.gone[0] === "paid" ? "Owner paid" : "Released") : oc[1])}</span>` : "",
    c.lien ? `<span class="tag l">${isLease(c) ? "Lease" : "Lien"}, ${esc(c.lien.split(" / ")[0])}</span>` : `<span class="tag c">No lien listed</span>`,
    newWant.has(lotKey(a, c)) ? `<span class="tag new">New</span>` : "",
    c.odd ? `<span class="tag bad">Odometer conflict</span>` : "",
    c.fail ? `<span class="tag warn">Failed inspection</span>` : "",
    c.hire ? `<span class="tag warn">Was for hire</span>` : "",
    hasHist(c) ? `<span class="tag ${bad ? "bad" : "warn"}">Past listing</span>` : "",
    c._re || c.again ? `<span class="tag">Listed before</span>` : "",
  ].join("");
};
const priceBits = c => `${c.est ? `<span><small>Similar sold</small><b>${range(c.est)}</b></span>` : ""}${c.val ? `<span><small>Book</small><b>${usd(round100(c.val.p50))}</b></span>` : ""}`;
const mineLine = (a, c) => { const o = rec(a, c), m = money(o.m); return [m != null ? `Max ${usd(m)}, bring ${usd(cash(m))}` : "", o.h && money(o.h) != null ? `went for ${usd(money(o.h))}` : "", o.t].filter(Boolean).join(", "); };
const saleTag = a => LIST.grouped || st.view === "sale" ? "" : `${a.borough} ${shortDate(a)}`;

// Compact row for scanning. Tap to open the car report.
function row({ a, c }) {
  const o = rec(a, c), ph = c.photo, sub = [saleTag(a), c.mi ? kmi(c) : "", c.body, c.drive, c.color].filter(Boolean), mine = mineLine(a, c);
  return `<article class="car row${c.lien ? " lien" : ""}${c.gone ? " dim" : ""}" data-k="${esc(lotKey(a, c))}">
    <button type="button" class="rowmain" data-open="${esc(lotKey(a, c))}">
      <span class="thumb">${ph ? `<img src="${esc(ph.img)}" alt="" loading="lazy" decoding="async">` : `<img class="noimg" src="assets/emblem-128.webp" alt="">`}<span class="rlot">${c.n}</span></span>
      <span class="rtxt">
        <span class="rname">${carName(c)}</span>
        ${sub.length ? `<span class="r2">${sub.map(esc).join(" · ")}</span>` : ""}
        <span class="r3">${tagsOf(a, c)}</span>
        ${c.est || c.val ? `<span class="rp">${priceBits(c)}</span>` : ""}
        ${mine ? `<span class="r4">${esc(mine)}</span>` : ""}
      </span>
    </button>
    <button class="star" type="button" aria-pressed="${!!o.s}" aria-label="Save lot ${c.n}">${ICON.star}</button>
  </article>`;
}

// Photo card. Everything deeper than a glance is in the report.
function card({ a, c }) {
  const s = rec(a, c), ph = c.photo, k = lotKey(a, c), yr = c.year || c.listYear;
  const shot = ph
    ? `<img src="${esc(ph.img)}" alt="Stock photo of a ${esc(c.make)} ${esc(c.model)}" loading="lazy" decoding="async">
       <div class="cap">${!ph.y ? "Stock photo of this model, year may differ" : ph.y === c.year ? "Stock photo" : `Stock photo of a ${ph.y}, closest year found`}</div>`
    : `<div class="nophoto"><img src="assets/emblem-128.webp" alt=""><span>No stock photo yet</span></div>`;
  const specs = [saleTag(a), c.mi ? kmi(c) : "", c.body, c.engine, c.drive, c.color, yr ? `${ageOf(yr)} old` : ""].filter(Boolean);
  return `<article class="car${c.lien ? " lien" : ""}${c.gone ? " dim" : ""}" data-k="${esc(k)}">
    <div class="shot" data-open="${esc(k)}">
      <div class="lotno"><small>Lot</small>${c.n}</div>
      <button class="star" type="button" aria-pressed="${!!s.s}" aria-label="Save lot ${c.n}">${ICON.star}</button>
      ${shot}
    </div>
    <div class="body">
      <button type="button" class="cardmain" data-open="${esc(k)}">
        <span class="title">${carName(c)}</span>${c.trim ? `<span class="trim">${esc(c.trim)}</span>` : ""}
        ${specs.length ? `<span class="specs">${specs.map(x => `<span>${esc(x)}</span>`).join("")}</span>` : ""}
        <span class="r3">${tagsOf(a, c)}</span>
        ${c.est || c.val ? `<span class="rp">${priceBits(c)}</span>` : ""}
        <span class="full">Full report${ICON.right}</span></button>
      <div class="note">
        <label class="mx"><span class="sr">Max bid for lot ${c.n}</span>
          <input data-f="m" inputmode="decimal" autocomplete="off" value="${esc(s.m || "")}" placeholder="Max bid $"></label>
        <label class="nt"><span class="sr">Notes for lot ${c.n}</span>
          <input data-f="t" value="${esc(s.t || "")}" placeholder="Condition, notes" enterkeyhint="done"></label>
      </div>
    </div>
  </article>`;
}

// The list paints in steps, so All sales (1,000 lots and up) opens fast on a phone.
const STEP = 40;
const itemHTML = x => x.g ? groupHTML(x.g, x.n) : modeOf() === "cards" ? card(x) : row(x);
function refresh(k) {                     // repaint one car after its report changed something
  const x = BY.get(k);
  if (!x || !DATA.auctions.length) return;
  renderTabs(wantHits());
  for (const el of $("list").querySelectorAll("article[data-k]")) if (el.dataset.k === k) { el.insertAdjacentHTML("afterend", itemHTML(x)); el.remove(); break; }
}
const io = "IntersectionObserver" in window
  ? new IntersectionObserver(es => { if (es.some(e => e.isIntersecting)) more(); }, { rootMargin: "1400px 0px" }) : null;
function more() {
  const el = $("list"), old = el.querySelector(".sentinel");
  if (old) { if (io) io.unobserve(old); old.remove(); }
  const end = io ? Math.min(LIST.items.length, LIST.i + STEP) : LIST.items.length;
  el.insertAdjacentHTML("beforeend", LIST.items.slice(LIST.i, end).map(itemHTML).join(""));
  LIST.i = end;
  if (end < LIST.items.length) {
    el.insertAdjacentHTML("beforeend", '<div class="sentinel" aria-hidden="true"></div>');
    io.observe(el.lastElementChild);
  }
}

function renderNews() {
  const up = DATA.auctions.filter(a => newSales.has(a.id)), parts = [];
  if (offline) parts.push(`<p class="off">Offline. Showing the lists saved on this phone${DATA.updated ? `, last checked ${esc(stamp(DATA.updated))}` : ""}.</p>`);
  if (newWant.size && !wantVisited && st.view !== "want")
    parts.push(`<button type="button" class="nw" data-view="want"><b>${plural(newWant.size, "new match", "new matches")}</b> for your Wanted list</button>`);
  for (const a of up.slice(0, 4))
    parts.push(`<button type="button" class="nw" data-go="${esc(a.id)}"><b>New list</b> ${esc(a.borough)} ${shortDate(a)}, ${a.cars.length} lots</button>`);
  if (up.length > 4) parts.push(`<p class="nwmore">And ${plural(up.length - 4, "more new list")}, marked with a dot on the dates.</p>`);
  if (up.length) parts.push(`<button type="button" class="nwx" data-seen="1">Mark seen</button>`);
  $("news").innerHTML = parts.join("");
}

// Wanted: the cars Jerry is hunting for. In other views a search can be saved to it with one tap.
function renderWant() {
  const el = $("want");
  if (st.view !== "want") {
    const q = st.q.trim().toLowerCase().replace(/\s+/g, " ");
    let h = "";
    if (q.length > 2 && wanted.includes(q)) h = `<p class="watching"><b>${esc(q)}</b> is on your Wanted list.</p>`;
    else if (q.length > 2) {
      const narrow = matcher(q, false), wide = matcher(q, true);
      let n = 0, w = 0;
      for (const { c } of BY.values()) { if (narrow(c)) n++; else if (wide(c)) w++; }
      if (n || !w) h = `<button type="button" class="watch" data-add="${esc(q)}">Add <b>${esc(q)}</b> to Wanted</button>`;   // not for VIN, plate or lien searches
    }
    el.innerHTML = h;
    return;
  }
  const typed = ($("wq") || {}).value || "", had = document.activeElement === $("wq");
  const chips = wanted.map(t => `<span class="wt${st.want === t ? " on" : ""}">
      <button type="button" class="wtgo" data-want="${esc(t)}" aria-pressed="${st.want === t}">${esc(t)}<b>${wantHits(t).length}</b></button>
      <button type="button" class="wtx" data-del="${esc(t)}" aria-label="Remove ${esc(t)}">×</button></span>`).join("");
  el.innerHTML = `<form class="wantadd" id="wantadd">
      <input id="wq" type="text" placeholder="Add a car, like tacoma or 2019+ rav4" aria-label="Car to watch for" autocomplete="off" autocapitalize="off" autocorrect="off" enterkeyhint="done">
      <button type="submit">Add</button></form>
    ${chips ? `<div class="wantlist">${chips}</div>` : ""}
    <p class="wanthelp">Every upcoming sale in every borough is checked. Add 2019+ to a car for that year or newer.</p>`;
  if (typed) $("wq").value = typed;
  if (had) $("wq").focus();
}

// Sold prices: every known hammer price, searchable.
let SOLDN = 40;
function renderSold() {
  const el = $("soldList");
  if (!EX.sold) { el.innerHTML = `<div class="panel">${waiting("sold")}</div>`; return; }
  for (const r of EX.sold) if (!r._w) {
    const core = [r[S.y], r[S.mk], r[S.md], r[S.tr], r[S.body]];
    r._w = core.join(" ").toLowerCase() + " " + core.map(sq).join(" "); r._h = r._w + " " + r[S.boro].toLowerCase(); r._y = r[S.y];
  }
  const q = st.sq.trim(), f = q ? matcher(q, true) : null, R = f ? EX.sold.filter(f) : EX.sold, a = R.map(r => r[S.amt]);
  const kind = [["No lien", 0], ["With a lien", 1]].map(([t, l]) => [t, R.filter(r => r[S.lien] === l).map(r => r[S.amt])]).filter(k => k[1].length >= 5);
  let top = "";
  if (!q) {
    const by = {};
    for (const r of EX.sold) (by[`${r[S.mk]} ${r[S.md]}`] = by[`${r[S.mk]} ${r[S.md]}`] || []).push(r[S.amt]);
    top = `<div class="panel"><h3>Most sold</h3><div class="models">${Object.entries(by).sort((p, q) => q[1].length - p[1].length).slice(0, 14)
      .map(([m, xs]) => `<button type="button" data-sq="${esc(m.toLowerCase())}"><b>${esc(m)}</b><span>${xs.length} sold, middle ${usd(nice50(quant(xs, .5)))}</span></button>`).join("")}</div></div>`;
  }
  const span = R.length ? [R[R.length - 1][S.date], R[0][S.date]] : null;
  el.innerHTML = R.length ? `<div class="panel"><div class="stats"><div><b>${fmtN(R.length)}</b><span>sold</span></div><div><b>${usd(nice50(quant(a, .5)))}</b><span>middle price</span></div><div><b>${usd(nice50(quant(a, .25)))} to ${usd(nice50(quant(a, .75)))}</b><span>middle half</span></div></div>
      ${q && R.length > 3 ? `<div class="k">Price by model year</div>${soldChart(R)}` : ""}
      ${kind.length === 2 ? `<p>${kind.map(([t, xs]) => `${t}: middle <b>${usd(nice50(quant(xs, .5)))}</b> (${xs.length})`).join(". ")}.</p>` : ""}
      <p class="src">Gross amounts from the city's Scofftow file, sales from ${fmtD(span[0])} to ${fmtD(span[1])}. New prices post about a week after a sale.</p></div>${top}
      <div class="panel"><h3>${q ? "Every match" : "Latest"}</h3><div class="soldlist">${R.slice(0, SOLDN).map(soldRow).join("")}</div>${R.length > SOLDN ? `<button type="button" class="moreb" data-more="1">Show more</button>` : ""}</div>`
    : `<div class="empty">Nothing like that has sold here since ${EX.sold.length ? fmtD(EX.sold[EX.sold.length - 1][S.date]) : "the log began"}.</div>`;
}
function extraReady(k) {
  if (!DATA.auctions.length) return;
  if (k === "sold" && st.view === "sold") renderSold();
  if (CUR) paintReport(false);
}

function render(scrollTop) {
  if (!DATA.auctions.length) { $("saleWhen").textContent = "No auction lists are posted right now."; return; }
  if (!DATA.auctions.some(a => a.borough === st.boro)) st.boro = DATA.auctions.some(a => a.borough === "Bronx") ? "Bronx" : DATA.auctions[0].borough;
  renderHeader();
  const W = wantHits();
  renderTabs(W);
  const sold = st.view === "sold";
  $("tools").hidden = $("lots").hidden = sold; $("soldv").hidden = !sold;
  if (sold) { renderSold(); if (scrollTop) window.scrollTo({ top: 0 }); return; }
  const P = pool();
  renderChips(P);
  const hitQ = st.q.trim() ? matcher(st.q, true) : null;
  const r = P.filter(({ a, c }) => {
    if (st.filter !== "all" && !FILTERS[st.filter]({ a, c })) return false;
    if (st.body !== "all" && c.body !== st.body) return false;
    if (st.where !== "all" && a.borough !== st.where) return false;
    if (hitQ && !hitQ(c)) return false;
    return true;
  });
  const big = x => x ?? 1e9, val = c => (c.val || {}).p50;
  const bySale = (p, q) => (p.a.date < q.a.date ? -1 : p.a.date > q.a.date ? 1 : 0) || p.a.borough.localeCompare(q.a.borough)
    || p.a.id.localeCompare(q.a.id) || p.c.n - q.c.n;
  r.sort({
    n: bySale,
    v: (p, q) => (val(q.c) || 0) - (val(p.c) || 0) || bySale(p, q),
    w: (p, q) => big(val(p.c)) - big(val(q.c)) || bySale(p, q),
    e: (p, q) => big((p.c.est || [])[1]) - big((q.c.est || [])[1]) || bySale(p, q),
    g: (p, q) => q.c._gap - p.c._gap || bySale(p, q),
    m: (p, q) => big(p.c.mi) - big(q.c.mi) || bySale(p, q),
    y: (p, q) => (q.c.year || 0) - (p.c.year || 0) || bySale(p, q),
    s: (p, q) => (q.c.stars || 0) - (p.c.stars || 0) || big(p.c.complaints) - big(q.c.complaints) || bySale(p, q),
    c: (p, q) => big(p.c.complaints) - big(q.c.complaints) || bySale(p, q),
    r: (p, q) => big(p.c.recalls) - big(q.c.recalls) || bySale(p, q),
  }[st.sort]);
  // in sale date order, lists that cover several sales get a header per sale
  LIST.grouped = st.view !== "sale" && st.sort === "n";
  const per = {};
  for (const x of r) per[x.a.id] = (per[x.a.id] || 0) + 1;
  LIST.items = []; LIST.i = 0;
  let last = null;
  for (const x of r) {
    if (LIST.grouped && x.a.id !== last) { LIST.items.push({ g: x.a, n: per[x.a.id] }); last = x.a.id; }
    LIST.items.push(x);
  }
  const sales = Object.keys(per).length;
  $("count").textContent = st.view === "sale"
    ? (r.length === P.length ? plural(r.length, "lot") : `${r.length} of ${plural(P.length, "lot")}`)
    : st.view === "want" ? (wanted.length ? `${plural(r.length, "match", "matches")} across ${plural(sales, "sale")}` : "")
    : `${plural(r.length, "lot")} across ${plural(sales, "sale")}${st.view === "all" ? ", upcoming only" : ""}`;
  seg($("mode"), [{ v: "list", label: "List" }, { v: "cards", label: "Cards" }], modeOf(), v => {
    modes[st.view] = v; put("modes", modes); render();
  });
  renderNews();
  renderTop(P);
  renderWant();
  const el = $("list");
  el.className = "grid " + modeOf() + (st.view === "mine" ? " mine" : "");
  el.innerHTML = "";
  if (r.length) more();
  else el.innerHTML = `<div class="empty">${
    st.view === "mine" && !P.length ? "Star a car or give it a max bid and it lands here, grouped by sale day in lot order, with the cash to bring."
    : st.view === "want" && !wanted.length ? "Add the cars you are hunting for. When one shows up on any list it appears here under its sale day, so you know which day to take off."
    : st.view === "want" && !P.length ? "None of your cars are on an upcoming list right now. Lists refresh at 6am and 6pm."
    : "No lots match these filters."}</div>`;
  if (st.view === "want") { seenWant(W); wantVisited = true; }
  if (scrollTop) window.scrollTo({ top: 0 });
}
$("q").addEventListener("input", e => {
  st.q = e.target.value;
  // nothing in this sale, so look across every sale
  if (st.view === "sale" && st.q.trim().length > 2 && !currentSale().cars.some(matcher(st.q, true))) { st.view = "all"; }
  render();
});
$("sort").addEventListener("change", e => { st.sort = e.target.value; render(); });

$("list").addEventListener("click", e => {
  const go = e.target.closest("[data-go]"), gd = e.target.closest("[data-guide]");
  if (go) { goSale(go.dataset.go); return; }
  if (gd) { openGuide(gd.dataset.guide); return; }
  const art = e.target.closest("article[data-k]");
  if (!art) return;
  const x = BY.get(art.dataset.k), b = e.target.closest(".star");
  if (b) {
    toggleStar(x.a, x.c); b.setAttribute("aria-pressed", String(isFav(x.a, x.c)));
    if (st.view === "mine" || st.filter === "star") render(); else renderChips(pool());
    return;
  }
  const o = e.target.closest("[data-open]");
  if (o) openCar(o.dataset.open, "push");
});
$("top").addEventListener("click", e => { const o = e.target.closest("[data-open]"); if (o) openCar(o.dataset.open, "push"); });
$("list").addEventListener("input", e => {
  const f = e.target.dataset.f, art = e.target.closest("article[data-k]");
  if (!f || !art) return;
  const x = BY.get(art.dataset.k), o = recW(x.a, x.c);
  o[f] = e.target.value; put("notes", saved); keep();
});
document.addEventListener("error", e => {       // a photo that will not load, or no signal
  const im = e.target;
  if (im.tagName !== "IMG" || im.classList.contains("noimg") || !im.closest(".thumb,.pimg,.shot")) return;
  if (im.closest(".shot")) { im.closest(".shot").insertAdjacentHTML("beforeend", '<div class="nophoto"><img class="noimg" src="assets/emblem-128.webp" alt=""><span>Photo unavailable</span></div>'); im.remove(); return; }
  im.className = "noimg"; im.src = "assets/emblem-128.webp";
}, true);
$("btnDays").addEventListener("click", openDays);
$("btnGuide").addEventListener("click", () => openGuide());
$("sq").addEventListener("input", e => { st.sq = e.target.value; SOLDN = 40; renderSold(); });
$("soldList").addEventListener("click", e => {
  const b = e.target.closest("button");
  if (!b) return;
  if (b.dataset.sq) { st.sq = $("sq").value = b.dataset.sq; SOLDN = 40; renderSold(); window.scrollTo({ top: 0 }); }
  else if (b.dataset.more) { SOLDN += 60; renderSold(); }
});

$("news").addEventListener("click", e => {
  const b = e.target.closest("button");
  if (!b) return;
  if (b.dataset.go) goSale(b.dataset.go);
  else if (b.dataset.view) setView(b.dataset.view);
  else if (b.dataset.seen) { sawSales([...newSales]); render(); }
});
$("want").addEventListener("click", e => {
  const b = e.target.closest("button");
  if (!b) return;
  if (b.dataset.add) { addWant(b.dataset.add); render(); }
  else if (b.dataset.del) {
    wanted = wanted.filter(t => t !== b.dataset.del); put("wanted", wanted);
    if (st.want === b.dataset.del) st.want = null;
    render();
  } else if (b.dataset.want) { st.want = st.want === b.dataset.want ? null : b.dataset.want; render(); }
});
$("want").addEventListener("submit", e => {
  e.preventDefault();
  const i = $("wq");
  addWant(i.value); i.value = "";
  render();
});

// Backup: stars, notes, max bids and the Wanted list as one piece of text, to keep somewhere safe or move to another phone.
const FIELDS = ["t", "v", "b", "x", "m", "k", "r", "h"];
$("bkCopy").addEventListener("click", async () => {
  const cars = Object.values(saved).filter(o => o && (o.s || o.t || o.m)).length;
  const text = JSON.stringify({ app: "auction-scout", v: 1, notes: saved, wanted });
  try {
    await navigator.clipboard.writeText(text);
    $("bkMsg").textContent = `Copied: ${plural(cars, "car")} with a star, note or max bid, and ${plural(wanted.length, "Wanted car")}. Paste it into Notes or a message to yourself.`;
  } catch (e) {
    $("bkIn").value = text; $("bkIn").select();
    $("bkMsg").textContent = "Copy is blocked here. The backup is in the box: select all of it and copy.";
  }
});
$("bkLoad").addEventListener("click", () => {
  let d = null;
  try { d = JSON.parse($("bkIn").value); } catch (e) {}
  if (!d || d.app !== "auction-scout" || !d.notes || typeof d.notes !== "object") {
    $("bkMsg").textContent = "That is not a backup from this site. Nothing was changed."; return;
  }
  let n = 0;
  for (const [k, o] of Object.entries(d.notes)) {
    if (saved[k] || !o || typeof o !== "object") continue;          // what is already on this phone wins
    const c = {};
    if (o.s) c.s = true;
    if (o._m) c._m = 1;
    for (const f of FIELDS) if (o[f] != null && o[f] !== "") c[f] = String(o[f]).slice(0, 500);
    saved[k] = c; n++;
  }
  let w = 0;
  for (const t of Array.isArray(d.wanted) ? d.wanted : [])
    if (typeof t === "string" && t.trim().length > 1 && !wanted.includes(t)) { wanted.push(t.slice(0, 80)); w++; }
  put("notes", saved); put("wanted", wanted);
  if (DATA.auctions.length) { migrate(); news(); render(); }
  $("bkIn").value = "";
  $("bkMsg").textContent = `Restored ${plural(n, "saved car")} and ${plural(w, "Wanted car")}. Anything already on this phone was kept.`;
});

// #sale=<id> opens one sale (calendar events link here), #car=<id>-<lot> one car report, #wanted, #mycars and #prices those tabs
function route(first) {
  const h = decodeURIComponent(location.hash.slice(1));
  if (h.startsWith("car=")) {
    const k = h.slice(4), x = BY.get(k);
    if (first && x) { st.boro = x.a.borough; st.auc = x.a.id; st.view = "sale"; }
    if (!first) { if (!CUR || lotKey(CUR.a, CUR.c) !== k) openCar(k); return false; }
    return true;
  }
  if (CUR) { shutCar(); if (!h) return false; }
  if (h === "favorites" || h === "mycars") st.view = "mine";
  else if (h === "wanted") st.view = "want";
  else if (h === "prices") st.view = "sold";
  else if (h.startsWith("sale=")) {
    const A = DATA.auctions.find(a => a.id === h.slice(5));
    if (A) { st.boro = A.borough; st.auc = A.id; st.view = "sale"; sawSales([A.id]); }
  } else return false;
  return true;
}
window.addEventListener("hashchange", () => { if (DATA.auctions.length && route(false)) render(true); });
window.addEventListener("popstate", () => { if (CUR && !location.hash.startsWith("#car=")) shutCar(); });

const stamp = iso => new Date(iso).toLocaleString([], { month: "numeric", day: "numeric", hour: "numeric", minute: "2-digit" });
fetch(`data/auctions.json?t=${Date.now()}`, { cache: "no-store" })
  .then(r => { if (!r.ok) throw new Error(r.status); offline = r.headers.get("x-scout-offline") === "1"; return r.json(); })
  .then(d => {
    DATA = d;
    DATA.auctions.sort((a, b) => (a.date < b.date ? -1 : a.date > b.date ? 1 : 0) || a.id.localeCompare(b.id));
    if (d.updated) $("upd").textContent = "Last checked " + stamp(d.updated) + ".";
    prep(); migrate(); news(); route(true);
    if (DATA.auctions.length) renderCalSubs();
    render();
    if (location.hash.startsWith("#car=")) openCar(decodeURIComponent(location.hash.slice(5)));
    loadExtra();
  })
  .catch(e => { console.error(e); $("saleHead").hidden = false; $("saleWhen").textContent = "Couldn't load the auction lists. Pull down to try again."; });

// Offline copy for the yard: sw.js keeps the last page and lists this phone loaded, and always tries the network first.
if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => {});
