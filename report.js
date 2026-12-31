// The full car report, the bid planner, the charts and the guide sheets. Loaded before app.js and shares its helpers.
// Deep data comes from three files the updater writes, fetched after the lists are on screen:
//   data/cars.json    per lot: state inspections, registration, camera tickets, earlier lists, similar sales
//   data/models.json  per model year: recalls in full, what owners complain about
//   data/sold.json    every known sale price
const $ = id => document.getElementById(id);
const EX = { cars: null, models: null, sold: null, soldBy: new Map(), fail: {} };
const extra = (a, c) => (EX.cars || {})[lotKey(a, c)] || {};
function loadExtra() {
  const one = (f, k, then) => fetch(`data/${f}.json`).then(r => { if (!r.ok) throw new Error(r.status); return r.json(); })
    .then(d => { then(d); }).catch(e => { console.error(f, e); EX.fail[k] = 1; }).then(() => extraReady(k));
  one("sold", "sold", d => { EX.sold = d.rows; EX.soldBy = new Map(d.rows.map(r => [r[0], r])); });
  one("cars", "cars", d => { EX.cars = d; });
  one("models", "models", d => { EX.models = d; });
}
// sold.json columns
const S = { id: 0, date: 1, boro: 2, y: 3, mk: 4, md: 5, tr: 6, body: 7, lien: 8, mi: 9, amt: 10 };
const waiting = k => EX.fail[k] ? `<p class="why">Could not load this part. Open the site again with signal.</p>` : `<p class="why">Loading.</p>`;

// ---------- money ----------
const TAX = 0.08875;                       // NYC sales tax, due in cash with the bid
const DMV = [181, 295];                    // title 50, plates 25, NYC use tax 30, MCTD 50, plus 26 to 140 registration by weight, 2 years
const cash = bid => Math.ceil(bid * (1 + TAX));
const quant = (xs, p) => { const s = [...xs].sort((a, b) => a - b), i = (s.length - 1) * p, a = Math.floor(i); return s[a] + (s[Math.min(a + 1, s.length - 1)] - s[a]) * (i - a); };
const compRows = (a, c) => (extra(a, c).cmp || []).map(id => EX.soldBy.get(id)).filter(Boolean);

function planHTML(a, c) {
  const o = rec(a, c), b = money(o.m), x = money(o.x) || 0, own = money(o.v), v = c.val;
  const base = own != null ? own : v ? round100(v.p25) : null, baseName = own != null ? "your value" : "the low end of book value";
  const out = [], amts = compRows(a, c).map(r => r[S.amt]);
  if (b == null) out.push(`<p class="why">Type a max bid to see the cash to bring and what you would be all in for.</p>`);
  else {
    const all = cash(b) + DMV[1] + x;
    out.push(`<div class="bigrow"><div><div class="k">Cash to bring</div><div class="big">${usd(cash(b))}</div><div class="why">Bid plus 8.875% sales tax, due on the spot</div></div>
      <div><div class="k">All in, about</div><div class="big">${usd(all)}</div><div class="why">Adds title, plates and 2 year registration (up to ${usd(DMV[1])})${x ? ` and ${usd(x)} of your costs` : ""}</div></div></div>`);
    if (amts.length) {
      const n = amts.filter(p => p < b).length;
      out.push(`<p><b>${usd(b)} would have beaten ${n} of the ${amts.length}</b> most similar cars sold at these auctions.</p>`);
    }
    if (c.lien) out.push(`<p class="hot"><b>This car has a lien.</b> ${esc(lienMath(o, c.bal, base))}</p>`);
    else if (base != null) out.push(all <= base ? `<p>That is ${usd(base - all)} under ${baseName} (${usd(base)}), before any repairs you did not list.</p>`
      : `<p class="hot">That is ${usd(all - base)} over ${baseName} (${usd(base)}).</p>`);
  }
  if (base != null && !c.lien) {
    const most = Math.floor((base - DMV[1] - x) / (1 + TAX) / 50) * 50;
    out.push(most > 0 ? `<p class="why">To be all in under ${baseName} the bid has to stop at ${usd(most)}. Key, tow and repairs come out of that, so list them in other costs.</p>`
      : `<p class="why">Costs alone are more than ${baseName}.</p>`);
  }
  return out.join("");
}

// ---------- charts ----------
const tick = n => n >= 1000 ? "$" + (n / 1000).toLocaleString("en-US", { maximumFractionDigits: 1 }) + "K" : "$" + n;
function niceMax(n) { const p = 10 ** Math.floor(Math.log10(Math.max(n, 1))); return [1, 1.5, 2, 3, 4, 5, 6, 8, 10].map(m => m * p).find(v => v >= n); }
const steps = max => { const p = 10 ** Math.floor(Math.log10(max)), s = max / p <= 1.5 ? p / 4 : max / p <= 3 ? p / 2 : max / p <= 6 ? p : 2 * p; const o = []; for (let v = 0; v <= max + 1e-6; v += s) o.push(v); return o; };
const tip = s => ` tabindex="0" data-tip="${esc(s)}"`;

// each similar sale is a dot on one price line, with the middle half shaded and the max bid marked
function compChart(rows, est, bid) {
  const W = 340, H = 92, L = 14, R = 14, Y = 44, max = niceMax(Math.max(...rows.map(r => r[S.amt]), bid || 0)), X = v => L + v / max * (W - L - R);
  const put = [], dots = [...rows].sort((p, q) => p[S.amt] - q[S.amt]).map(r => {
    const x = X(r[S.amt]); let lane = 0;
    while (put.some(p => p.lane === lane && Math.abs(p.x - x) < 10)) lane = lane <= 0 ? -lane + 1 : -lane;
    put.push({ x, lane });
    const y = Y + Math.max(-2, Math.min(2, lane)) * 10;
    return `<g${tip(`${usd(r[S.amt])}, ${r[S.y]} ${r[S.md]}${r[S.mi] ? `, ${fmtN(r[S.mi])} mi` : ""}, ${fmtD(r[S.date])}`)}><circle cx="${x}" cy="${y}" r="12" fill="transparent"/><circle class="pt" cx="${x}" cy="${y}" r="4.5"/></g>`;
  }).join("");
  const mark = bid != null ? `<line class="ref" x1="${X(bid)}" x2="${X(bid)}" y1="16" y2="70"/><text class="reft" x="${Math.min(W - 6, Math.max(6, X(bid)))}" y="11" text-anchor="${X(bid) > W * .7 ? "end" : X(bid) < W * .3 ? "start" : "middle"}">Your max ${usd(bid)}</text>` : "";
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Prices of ${rows.length} similar cars, ${usd(Math.min(...rows.map(r => r[S.amt])))} to ${usd(Math.max(...rows.map(r => r[S.amt])))}">
    <rect class="band" x="${X(est[0])}" y="18" width="${Math.max(2, X(est[2]) - X(est[0]))}" height="52" rx="4"/>
    <line class="axis" x1="${L}" x2="${W - R}" y1="70" y2="70"/>
    ${steps(max).map((v, i, all) => `<text class="tk" x="${X(v)}" y="85" text-anchor="${i === 0 ? "start" : i === all.length - 1 && X(v) > W - 24 ? "end" : "middle"}">${tick(v)}</text>`).join("")}
    ${dots}${mark}</svg>`;
}

// odometer readings at state inspections over time
function mileChart(pts) {
  const W = 340, H = 150, L = 40, R = 16, T = 18, B = 24, t = d => +parse(d);
  const a = t(pts[0][0]), z = t(pts[pts.length - 1][0]), max = niceMax(Math.max(...pts.map(p => p[1])));
  const X = d => L + (z === a ? .5 : (t(d) - a) / (z - a)) * (W - L - R), Y = m => H - B - m / max * (H - T - B);
  const line = pts.map(p => `${X(p[0]).toFixed(1)},${Y(p[1]).toFixed(1)}`).join(" L"), last = pts[pts.length - 1];
  const kk = n => n >= 1000 ? Math.round(n / 1000) + "K" : String(n);
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Odometer from ${fmtN(pts[0][1])} in ${pts[0][0].slice(0, 4)} to ${fmtN(last[1])} in ${last[0].slice(0, 4)}">
    ${[0, max / 2, max].map(v => `<line class="axis" x1="${L}" x2="${W - R}" y1="${Y(v)}" y2="${Y(v)}"/><text class="tk" x="${L - 6}" y="${Y(v) + 4}" text-anchor="end">${kk(v)}</text>`).join("")}
    <path class="area" d="M${line} L${X(last[0])},${H - B} L${X(pts[0][0])},${H - B} Z"/><path class="ln" d="M${line}"/>
    ${pts.map(p => `<g${tip(`${fmtN(p[1])} miles, ${fmtD(p[0])}`)}><circle cx="${X(p[0])}" cy="${Y(p[1])}" r="12" fill="transparent"/><circle class="pt" cx="${X(p[0])}" cy="${Y(p[1])}" r="4.5"/></g>`).join("")}
    <text class="lab" x="${W - R}" y="${Math.max(12, Y(last[1]) - 10)}" text-anchor="end">${fmtN(last[1])}</text>
    <text class="tk" x="${L}" y="${H - 7}">${pts[0][0].slice(0, 4)}</text><text class="tk" x="${W - R}" y="${H - 7}" text-anchor="end">${last[0].slice(0, 4)}</text></svg>`;
}

// every sale of the cars searched for: model year across, price up
function soldChart(rows) {
  const W = 340, H = 190, L = 40, R = 12, T = 12, B = 24;
  const ys = rows.map(r => r[S.y]), y0 = Math.min(...ys), y1 = Math.max(...ys), max = niceMax(Math.max(...rows.map(r => r[S.amt])));
  const X = y => L + (y1 === y0 ? .5 : (y - y0) / (y1 - y0)) * (W - L - R - 12) + 6, Y = v => H - B - v / max * (H - T - B);
  const mid = [...new Set([y0, Math.round((y0 + y1) / 2), y1])];
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Sale price by model year for ${rows.length} cars">
    ${[0, max / 2, max].map(v => `<line class="axis" x1="${L}" x2="${W - R}" y1="${Y(v)}" y2="${Y(v)}"/><text class="tk" x="${L - 6}" y="${Y(v) + 4}" text-anchor="end">${tick(v)}</text>`).join("")}
    ${mid.map(y => `<text class="tk" x="${X(y)}" y="${H - 7}" text-anchor="middle">${y}</text>`).join("")}
    ${rows.map(r => `<g${rows.length <= 80 ? tip(`${usd(r[S.amt])}, ${r[S.y]} ${r[S.mk]} ${r[S.md]}${r[S.mi] ? `, ${fmtN(r[S.mi])} mi` : ""}`) : ""}>${rows.length <= 80 ? `<circle cx="${X(r[S.y])}" cy="${Y(r[S.amt])}" r="12" fill="transparent"/>` : ""}<circle class="pt${rows.length > 80 ? " sm" : ""}" cx="${X(r[S.y])}" cy="${Y(r[S.amt])}" r="${rows.length > 80 ? 3 : 4.5}"/></g>`).join("")}</svg>`;
}
function showTip(g) {
  document.querySelectorAll(".chart .on").forEach(x => x.classList.remove("on"));
  const t = $("tip");
  if (!g) { t.hidden = true; return; }
  g.classList.add("on");
  t.textContent = g.dataset.tip; t.hidden = false;
  const r = g.lastElementChild.getBoundingClientRect(), w = t.offsetWidth;
  t.style.left = Math.max(8, Math.min(innerWidth - w - 8, r.left + r.width / 2 - w / 2)) + "px";
  t.style.top = Math.max(8, r.top - t.offsetHeight - 8) + "px";
}
document.addEventListener("pointerover", e => { const g = e.target.closest && e.target.closest("[data-tip]"); if (g) showTip(g); else if (!$("tip").hidden) showTip(null); });
document.addEventListener("focusin", e => { const g = e.target.closest && e.target.closest("[data-tip]"); if (g) showTip(g); });
document.addEventListener("scroll", () => { if (!$("tip").hidden) showTip(null); }, true);

// ---------- what stands out ----------
// Each line is a fact with a source. Nothing found is said as nothing found, never as good news.
const saleDay = a => parse(a.date);
const daysBetween = (p, q) => Math.round((q - p) / 864e5);
function standouts(a, c) {
  const x = extra(a, c), out = [], h = c.history || {}, yr = c.year || c.listYear, add = (k, t) => out.push([k, t]);
  if (c.lien) add("bad", isLease(c) ? `Owned by a lease company (${c.lien.split(" / ")[0]}). It can take the car back.` : `Lien held by ${c.lien.split(" / ")[0]}. The lender can repossess it from you.`);
  else add("plus", "No lienholder on the city's list. The Sheriff does not vouch for liens.");
  if (c.odd) add("bad", "Odometer readings go down between state inspections. The true miles are in doubt.");
  else if (c.mi) {
    const per = yr ? c.mi / Math.max(1, +c.miAt.slice(0, 4) - yr) : 0;
    add(per && per <= 9000 ? "plus" : per > 18000 ? "warn" : "info", `${fmtN(c.mi)} miles at the state inspection on ${fmtD(c.miAt)}${per ? `, about ${fmtN(round100(per))} a year` : ""}.`);
  } else if (EX.cars && VIN_RX.test(c.vin || "")) add("info", "No odometer reading on file with New York State.");
  const ins = x.insp || [], last = ins[ins.length - 1];
  if (c.fail) add("warn", `Failed at its last state inspection, ${last ? fmtD(last[0]) : ""}${last && last[3] === "FAIL" ? ". The engine computer test failed" : ""}.`);
  else if (last && last[2] === "PASS") add(daysBetween(parse(last[0]), saleDay(a)) < 400 ? "plus" : "info", `Passed its last state inspection on ${fmtD(last[0])}.`);
  if (c.hire) add("warn", `Was registered as a taxi, livery or rental${c.hire !== "1" ? `, as late as ${fmtD(c.hire)}` : ""}.`);
  if (x.org) add("info", "Last registered to a business, not a person.");
  for (const f of (h.flags || []).slice(0, 3)) add(f.lvl === "bad" ? "bad" : "warn", `Past listing: ${f.t}`);
  if ((x.speed || 0) >= 10) add("warn", `${x.speed} speed camera tickets on this plate in 2 years.`);
  const M = (EX.models || {})[c.sk], top = M && M.prob && M.prob[0];
  if (top && M.c >= 20 && top[1] >= 10 && top[1] / M.c >= .12)
    add("warn", `${top[0]}: in ${top[1]} of ${fmtN(M.c)} owner complaints for this model year${top[2] ? `, usually near ${fmtN(top[2])} miles` : ""}.`);
  const stop = M && (M.rec || []).find(r => r.stop || r.out);
  if (stop) add("bad", `A recall for this model year says ${stop.stop ? "do not drive it" : "park it outside, away from buildings"} until fixed. Check this VIN.`);
  if (c.tow) { const n = daysBetween(parse(c.tow), saleDay(a)); if (n > 20) add("info", `Towed ${fmtD(c.tow)}, so ${n} days sitting by sale day.`); }
  if (c.before) add("info", `Sold here before for ${usd(c.before[2])} on ${fmtD(c.before[0])} in ${c.before[1]}.`);
  else if (c.again) add("info", `On ${plural(c.again, "earlier list")} and back again.`);
  return out;
}
const MARK = { bad: "!", warn: "!", plus: "+", info: "i" };

function outcome(a, c) {
  if (c.gone) return ["gone", c.gone[0] === "paid" ? `Owner paid${c.gone[1] ? " " + fmtD(c.gone[1]) : ""}` : "Released, off the sale", c.gone[0] === "paid"
    ? "The city's file shows the owner paid and can take this car back. Expect it to be pulled from the sale." : "The city's file shows this car was released. Expect it to be pulled from the sale."];
  if (c.sold > 0) return ["sold", `Sold ${usd(c.sold)}`, `Sold at this auction for ${usd(c.sold)}, the gross amount in the city's file.`];
  if (c.sold === 0) return ["sold", "Sold", "Sold at this auction. The city has not posted the price yet, usually about a week."];
  if (c.later) return ["sold", `Sold later ${usd(c.later[2])}`, `Not sold here. Sold ${fmtD(c.later[0])} in ${c.later[1]} for ${usd(c.later[2])}.`];
  if (a.date < today) return ["", "No result yet", "The sale has passed and the city's file has no result for this car yet."];
  return null;
}

// ---------- yard checklist ----------
const YARD = [
  ["vin", "VIN plate at the windshield matches the list"], ["flood", "No mud, silt or water line in the trunk, spare well or seat tracks"],
  ["leak", "Nothing dripping under the engine, transmission or axle"], ["cat", "Catalytic converter is still there"],
  ["frame", "Panel gaps even, no crushed rails or fresh undercoat"], ["bags", "Airbags in place, no covers cut or missing"],
  ["tires", "Four tires holding air, tread left, wheels straight"], ["glass", "Glass, lights and mirrors whole"],
  ["rust", "No rot on rockers, frame or brake lines"], ["steer", "Steering column and ignition not broken into"], ["in", "Seats, dash and screens there, no mold smell"],
];
const TIPS = {
  "Transmission": "Transmission trouble is a common owner complaint on this model. Look for red or brown fluid under the middle of the car.",
  "Burns or leaks oil": "Owners often report oil burning or leaks. Look for oil on the engine and soot in the tailpipe.",
  "Engine failure": "Owners often report engine failures. Look for oil on the block, missing parts or an engine already opened up.",
  "Overheats or loses coolant": "Owners often report coolant loss. Look for dried crust around the radiator, hoses and coolant tank.",
  "Rust": "Owners often report rust. Look at the frame, subframe and brake lines.",
  "Suspension": "Owners often report suspension trouble. Look for a sagging corner or a wheel sitting at an angle.",
  "Fuel smell, leak or pump": "Owners often report fuel leaks or smells. Smell around the tank and under the hood.",
  "Won't start or drains the battery": "Owners often report no start or battery drain. Budget for a battery at least.",
  "Doors, locks or windows": "Owners often report door, lock or window trouble. Look for a window dropped in the door.",
};
function checklist(a, c) {
  const M = (EX.models || {})[c.sk], ks = new Set((rec(a, c).k || "").split(",").filter(Boolean));
  const own = M ? (M.prob || []).filter(p => TIPS[p[0]] && M.c >= 20 && p[1] >= 10 && p[1] / M.c >= .08).slice(0, 3).map(p => ["p" + sq(p[0]).slice(0, 8), TIPS[p[0]]]) : [];
  return `<div class="ticks">${[...own, ...YARD].map(([k, t]) => `<label class="tickrow${k[0] === "p" ? " own" : ""}"><input type="checkbox" data-tick="${k}"${ks.has(k) ? " checked" : ""}><span>${esc(t)}</span></label>`).join("")}</div>`;
}

// ---------- the report ----------
const sec = (id, title, html) => html ? `<section class="sec" id="s_${id}"><h3>${title}</h3>${html}</section>` : "";
const srcNote = s => `<p class="src">${s}</p>`;

function priceSec(a, c) {
  if (!c.est) return `<p class="why">Not enough similar cars have sold at these auctions to give a range.</p>`;
  const rows = compRows(a, c), [lo, md, hi] = c.est;
  return `<div class="bigrow one"><div><div class="big">${usd(lo)} to ${usd(hi)}</div><div class="why">Middle half of the ${rows.length || 20} most similar cars sold at these auctions. Middle one ${usd(md)}.</div></div></div>
    ${rows.length ? `<div id="cmpChart">${compChart(rows, c.est, money(rec(a, c).m))}</div>
    <details class="fold"><summary>See the ${rows.length} sales</summary><div class="soldlist">${rows.map(soldRow).join("")}</div></details>` : waiting("sold")}
    ${srcNote("Closest by model, year, body, miles and lien, closest first. Tested on 1,425 sales, each priced only from sales before it: about half landed inside the range, a quarter under it and a quarter over. A guide to what bidders paid, not this car's price.")}`;
}
function soldRow(r) {
  return `<div class="sx"><div class="sr1"><b>${r[S.y]} ${esc(r[S.mk])} ${esc(r[S.md])}</b><span class="why">${[r[S.tr], r[S.mi] ? `${fmtN(r[S.mi])} mi` : "", r[S.lien] ? "had a lien" : "", `${r[S.boro]} ${fmtD(r[S.date])}`].filter(Boolean).map(esc).join(" · ")}</span></div><b class="amt">${usd(r[S.amt])}</b></div>`;
}

function bookSec(c) {
  if (!c.model) return "";
  const v = c.val, m = milesEst(c), mid = m && round1k((m.lo + m.hi) / 2), url = m && kbbURL(c, mid), what = `a used ${c.year} ${esc(c.make)} ${esc(c.model)}`;
  return `${v ? `<div class="bigrow one"><div><div class="big">${usd(round100(v.p50))}</div><div class="why">${usd(round100(v.p25))} to ${usd(round100(v.p75))} for the middle half of ${fmtN(v.n)} loans on ${what}, ${ymLabel(v.from)} to ${ymLabel(v.to)}.</div></div></div>`
    : `<p class="why">Fewer than 10 loans for ${what} in public SEC filings from the last 12 months.</p>`}
    ${m ? `<p>Miles today, estimate: <b>${m.lo === m.hi ? `at least ${fmtN(m.lo)}` : `${fmtN(m.lo)} to ${fmtN(m.hi)}`}</b>. <span class="why">${esc(m.why)}.</span></p>` : ""}
    ${url ? `<div class="hbtns"><a href="${esc(url)}" target="_blank" rel="noopener">KBB value at ${fmtN(mid)} miles</a></div>` : ""}
    ${v ? srcNote("NADA or Kelley Blue Book value lenders recorded, from public SEC loan filings. Those are cars dealers sold, in running shape, any trim. Not this car.") : ""}`;
}

function lienSec(a, c) {
  if (!c.lien) return `<p>No lienholder is on the city's list for this car.</p><p class="why">The Sheriff is not responsible for telling bidders about liens, so the list may not be complete.</p>`;
  const k = lienKind(c.lien);
  return `<div class="lienbar l">${ICON.lock}<span>Lien held by <b>${esc(c.lien)}</b>${k ? ` <em>${k[1]}</em>` : ""}</span></div>
    ${k ? `<p><b>${esc(k[2])}</b></p>` : ""}
    <p>You buy it subject to this lien. The lienholder can repossess it from you, and the Sheriff does not tell bidders about liens.</p>
    <p>The amount owed is private. Lenders give a payoff only to the borrower or someone the borrower authorizes in writing, so it cannot be looked up before the sale.</p>
    ${balHTML(c, k)}<p class="why">The bid planner above does the underwater math with your numbers.</p>`;
}

function recordSec(a, c) {
  if (!EX.cars) return waiting("cars");
  const x = extra(a, c), ins = x.insp || [], pts = ins.filter(r => r[1] > 0), fail = v => v === "FAIL" ? "Failed" : v === "PASS" ? "Passed" : "";
  const facts = [
    ["Color", c.color], ["Last new registration", x.reg ? `${fmtD(x.reg)}${x.org ? ", to a business" : ""}` : ""],
    ["For hire use", c.hire ? (c.hire === "1" ? "Yes" : `Last seen ${fmtD(c.hire)}`) : ""],
    ["Speed camera tickets", x.speed ? `${x.speed} in 2 years` : ""], ["Red light tickets", x.red ? `${x.red} in 2 years` : ""],
    ["Towed", c.tow ? fmtD(c.tow) : ""], ["Earlier lists", (x.lists || []).map(l => `${l[1]} ${fmtD(l[0])}`).join(", ")],
  ].filter(f => f[1]);
  const chartPts = pts.filter((p, i) => i === 0 || p[0] !== pts[i - 1][0]);
  return `${chartPts.length > 1 ? `<div class="k">Odometer at state inspections</div>${mileChart(chartPts)}` : ""}
    ${ins.length ? `<details class="fold"${chartPts.length > 1 ? "" : " open"}><summary>${plural(ins.length, "state inspection")}</summary><div class="soldlist">${[...ins].reverse().map(r =>
      `<div class="sx"><div class="sr1"><b>${fmtD(r[0])}</b><span class="why">${[fail(r[2]) && `Safety ${fail(r[2]).toLowerCase()}`, fail(r[3]) && `Engine computer ${fail(r[3]).toLowerCase()}`].filter(Boolean).join(" · ") || "No result on file"}</span></div><b class="amt">${r[1] ? `${fmtN(r[1])} mi` : "No reading"}</b></div>`).join("")}</div></details>`
      : `<p class="why">${VIN_RX.test(c.vin || "") ? "New York State has no inspection on file for this VIN. It may be registered in another state." : "No full VIN, so state records cannot be searched."}</p>`}
    ${facts.length ? `<dl class="kv">${facts.map(([k, v]) => `<dt>${k}</dt><dd>${esc(v)}</dd>`).join("")}</dl>` : ""}
    ${srcNote(`State inspection and registration records by VIN, city tickets by plate. Color comes from the registration, or from what officers wrote on tickets. Tickets follow the plate, which can move between cars.`)}`;
}

function knownSec(c) {
  if (!c.sk) return "";
  if (!EX.models) return waiting("models");
  const M = EX.models[c.sk];
  if (!M) return `<p class="why">NHTSA has nothing filed under this model and year.</p>`;
  const ps = M.prob || [], max = Math.max(1, ...ps.map(p => p[1]));
  return ps.length ? `<p>What owners of the ${c.year} ${esc(c.model)} report, out of ${fmtN(M.c)} complaints:</p>
    <div class="bars">${ps.map(p => `<div class="barrow"><div class="bl">${esc(p[0])}${p[2] ? `<span class="why">usually near ${fmtN(p[2])} miles</span>` : ""}</div><div class="bt"><i style="width:${(p[1] / max * 82).toFixed(1)}%"></i><b>${p[1]}</b></div></div>`).join("")}</div>
    ${c.mi ? `<p class="why">This car read ${fmtN(c.mi)} miles in ${c.miAt.slice(0, 4)}.</p>` : ""}
    ${srcNote("Counted from the text of complaints owners filed with NHTSA. One complaint can count in more than one line. About the model year, not this car.")}`
    : `<p class="why">${M.c ? `Only ${plural(M.c, "complaint")} on file, too few to show a pattern.` : "No complaints on file for this model year."}</p>`;
}

function recallSec(c) {
  if (!c.sk) return "";
  if (!EX.models) return waiting("models");
  const rs = (EX.models[c.sk] || {}).rec || [], vin = VIN_RX.test(c.vin || "");
  const one = r => `<details class="fold rec"><summary><span>${esc(r.part || "Recall")}${r.stop ? ' <i class="tag bad">Do not drive</i>' : r.out ? ' <i class="tag bad">Park outside</i>' : ""}</span><span class="why">${r.at ? monthYear(r.at) : ""}</span></summary>
      <p>${esc(r.what)}</p>${r.risk ? `<p><b>Risk.</b> ${esc(r.risk)}</p>` : ""}${r.fix ? `<p><b>Fix.</b> ${esc(r.fix)}</p>` : ""}<p class="why">Campaign ${esc(r.id)}</p></details>`;
  return `${vin ? `<div class="hbtns"><a href="https://www.nhtsa.gov/recalls?vin=${esc(c.vin)}" target="_blank" rel="noopener">Check this VIN for open recalls</a></div>` : ""}
    ${rs.length ? rs.slice(0, 4).map(one).join("") + (rs.length > 4 ? `<details class="fold"><summary>${rs.length - 4} more</summary>${rs.slice(4).map(one).join("")}</details>` : "") : `<p class="why">No recalls on file under this model and year.</p>`}
    ${rs.length ? srcNote("Recalls for the model year. A dealer does recall work free. Only the VIN check says whether this car's were done.") : ""}`;
}

function reportHTML(a, c) {
  const o = rec(a, c), ph = c.photo, yr = c.year || c.listYear, oc = outcome(a, c), k = lotKey(a, c);
  const nav = LIST.items.filter(x => !x.g).map(x => lotKey(x.a, x.c)), at = nav.indexOf(k);
  const so = standouts(a, c), feats = c.features || [], vin = VIN_RX.test(c.vin || "");
  const fld = (f, label, hint) => `<label><span>${label}</span><input inputmode="decimal" autocomplete="off" data-f="${f}" value="${esc(o[f] || "")}" placeholder="${hint}"></label>`;
  const specs = [c.body, c.engine, c.drive, yr ? `${ageOf(yr)} old` : "", c.color].filter(Boolean);
  const kv = [["Trim", c.trim], ["Transmission", c.trans], ["Power", c.hp ? `${c.hp} hp` : ""], ["Seats", c.seats], ["Built in", c.plant], ["Plate", c.plate],
    ["VIN", vin ? c.vin : c.vin], ["Crash or fire", c.crashFire ? `${c.crashFire} complaints` : ""], ["Stars for", c.starsFor], ["NHTSA files as", c.nhtsaAs]].filter(f => f[1]);
  const price = sec("price", "What it may sell for", priceSec(a, c)), hist = histHTML(c);
  const done = a.date <= today && !c.gone ? `<div class="res"><button type="button" data-res="w" aria-pressed="${o.r === "w"}">I won it</button><button type="button" data-res="l" aria-pressed="${o.r === "l"}">Went to someone else</button>
      <label class="sr" for="hp">Price it went for</label><input id="hp" data-f="h" inputmode="decimal" autocomplete="off" value="${esc(o.h || "")}" placeholder="Went for $"></div>` : "";
  const jump = [["price", "Price"], ["plan", "Bid planner"], ["lien", "Lien"], ["rec", "Miles"], ["hist", "History"], ["known", "Problems"], ["recall", "Recalls"], ["yard", "Checklist"], ["spec", "Specs"]];
  return `<div class="rp-top"><button type="button" class="ib" data-act="close" aria-label="Close">${ICON.x}</button>
      <div class="rp-n">${at >= 0 ? `${at + 1} of ${nav.length}` : ""}</div>
      <button type="button" class="ib" data-act="prev" aria-label="Previous car"${at > 0 ? "" : " disabled"}>${ICON.left}</button>
      <button type="button" class="ib" data-act="next" aria-label="Next car"${at >= 0 && at < nav.length - 1 ? "" : " disabled"}>${ICON.right}</button>
      <button type="button" class="ib" data-act="share" aria-label="Share">${ICON.share}</button></div>
    <div class="rp-scroll" id="rpScroll" data-k="${esc(k)}">
      <div class="shot">${ph ? `<img src="${esc(ph.img)}" alt="Stock photo of a ${esc(c.make)} ${esc(c.model)}"><div class="cap">${!ph.y ? "Stock photo of this model, year may differ" : ph.y === c.year ? "Stock photo, not this car" : `Stock photo of a ${ph.y}, not this car`}</div>` : `<div class="nophoto"><img src="assets/emblem-128.webp" alt=""><span>No stock photo yet</span></div>`}
        <div class="lotno"><small>Lot</small>${c.n}</div></div>
      <div class="rp-head"><h2 id="rpTitle">${carName(c)}</h2>${c.trim ? `<div class="trim">${esc(c.trim)}</div>` : ""}
        <button type="button" class="rp-sale" data-act="sale">${ICON.cal}<span><b>${esc(a.borough)}</b> ${shortDate(a)}${a.time ? ", " + esc(a.time) : ""}, ${dayWord(a).toLowerCase()}</span></button>
        ${specs.length ? `<div class="specs">${specs.map(s => `<span>${esc(s)}</span>`).join("")}</div>` : ""}
        ${oc ? `<div class="oc ${oc[0]}">${esc(oc[2])}</div>` : ""}${done}
        ${(c.flags || []).map(f => `<div class="flag">${esc(f)}</div>`).join("")}</div>
      <nav class="rail jump" aria-label="Sections">${jump.map(([i, t]) => `<button type="button" data-jump="${i}">${t}</button>`).join("")}</nav>
      ${sec("top", "What stands out", `<ul class="so">${so.map(([l, t]) => `<li class="${l}"><i aria-hidden="true">${MARK[l]}</i><span>${esc(t)}</span></li>`).join("")}</ul>${srcNote("From public records. Nobody has looked at this car, and what is not on file does not show here.")}`)}
      ${price}
      ${sec("plan", "Bid planner", `<div class="row3">${fld("m", "Max bid", "$")}${fld("x", "Other costs", "Key, tow, fix")}${fld("v", "Worth to you", c.val ? "Book if blank" : "$")}</div><div id="planOut" class="plan">${planHTML(a, c)}</div>`)}
      ${sec("lien", "Lien", lienSec(a, c))}
      ${sec("book", "Book value", bookSec(c))}
      ${sec("rec", "Miles and New York records", recordSec(a, c))}
      ${sec("hist", "Past listings elsewhere", hist)}
      ${sec("known", "Known problems", knownSec(c))}
      ${sec("recall", `Recalls${c.recalls ? ` <span class="ct">${c.recalls}</span>` : ""}`, recallSec(c))}
      ${sec("yard", "At the yard", checklist(a, c) + `<label class="nt"><span class="k">Notes</span><textarea data-f="t" rows="2" placeholder="Condition, what you saw">${esc(o.t || "")}</textarea></label>`)}
      ${sec("spec", "Safety and specs", `${c.model ? `<div class="safety"><div><div class="v">${c.stars ? starsHTML(c.stars) : "Not rated"}</div><div class="k">NHTSA crash rating</div></div><div><div class="v">${c.recalls ?? "No data"}</div><div class="k">Recalls</div></div><div><div class="v">${c.complaints ?? "No data"}</div><div class="k">Complaints</div></div></div>` : ""}
        ${feats.length ? `<div class="k">Standard on this model</div><div class="feats">${feats.map(f => `<span>${esc(f)}</span>`).join("")}</div>` : ""}
        <dl class="kv">${kv.map(([n, v]) => `<dt>${n}</dt><dd>${n === "VIN" ? `<span class="vin">${esc(v)}</span>` : esc(v)}</dd>`).join("")}</dl>
        ${vin ? `<div class="hbtns"><button type="button" data-act="copy">Copy VIN</button><a href="https://www.google.com/search?q=%22${esc(c.vin)}%22" target="_blank" rel="noopener">Google the VIN</a><a href="https://www.nicb.org/vincheck" target="_blank" rel="noopener">NICB theft check</a></div>` : ""}
        ${ph ? `<p class="credit">Photo: <a href="${esc(ph.page)}" target="_blank" rel="noopener">${esc(ph.by || "Wikimedia Commons")}</a>${ph.lic ? `, ${esc(ph.lic)}` : ""}</p>` : ""}`)}
    </div>
    <div class="rp-bar" data-k="${esc(k)}"><button type="button" class="star" data-act="star" aria-pressed="${!!o.s}" aria-label="Save lot ${c.n}">${ICON.star}</button>
      <label class="mx"><span class="sr">Max bid</span><input data-f="m" inputmode="decimal" autocomplete="off" value="${esc(o.m || "")}" placeholder="Max bid $"></label>
      <div class="barout" id="barOut">${barOut(a, c)}</div></div>`;
}
function barOut(a, c) {
  const b = money(rec(a, c).m);
  return b != null ? `<span>Bring</span><b>${usd(cash(b))}</b>` : c.est ? `<span>Similar sold</span><b>${range(c.est)}</b>` : "";
}

// ---------- opening, closing, moving ----------
let CUR = null, lastFocus = null;
function paintReport(top) {
  const el = $("report"), s = $("rpScroll"), y = top || !s ? 0 : s.scrollTop, open = top || !s ? [] : [...s.querySelectorAll("details")].map(d => d.open);
  el.innerHTML = reportHTML(CUR.a, CUR.c);
  if (!top) { const ds = $("rpScroll").querySelectorAll("details"); if (ds.length === open.length) ds.forEach((d, i) => { d.open = open[i]; }); $("rpScroll").scrollTop = y; }
}
function openCar(k, how) {
  const x = BY.get(k);
  if (!x) { toast("That car is no longer on a list."); return false; }
  const was = CUR;
  CUR = x;
  if (how === "push") history.pushState({ car: 1 }, "", "#car=" + encodeURIComponent(k));
  else if (how === "swap") history.replaceState(history.state, "", "#car=" + encodeURIComponent(k));
  if (!was) lastFocus = document.activeElement;
  $("report").hidden = false; document.body.classList.add("lock");
  paintReport(true);
  if (!was) $("report").focus({ preventScroll: true });
  if (was) refresh(lotKey(was.a, was.c));
  return true;
}
function shutCar() {
  if (!CUR) return;
  const k = lotKey(CUR.a, CUR.c);
  CUR = null; showTip(null);
  $("report").hidden = true; $("report").innerHTML = ""; document.body.classList.remove("lock");
  refresh(k);
  if (lastFocus && document.contains(lastFocus)) lastFocus.focus({ preventScroll: true });
}
function closeCar() { if (history.state && history.state.car) history.back(); else { history.replaceState(null, "", location.pathname); shutCar(); } }
function moveCar(d) {
  const nav = LIST.items.filter(x => !x.g).map(x => lotKey(x.a, x.c)), i = nav.indexOf(lotKey(CUR.a, CUR.c));
  if (i >= 0 && nav[i + d]) openCar(nav[i + d], "swap");
}

$("report").addEventListener("click", async e => {
  const b = e.target.closest("button");
  if (!b || !CUR) return;
  const { a, c } = CUR, act = b.dataset.act;
  if (b.dataset.jump) { const s = $("s_" + b.dataset.jump); if (s) $("rpScroll").scrollTo({ top: s.offsetTop - 56, behavior: "smooth" }); }
  else if (act === "close") closeCar();
  else if (act === "prev") moveCar(-1);
  else if (act === "next") moveCar(1);
  else if (act === "star") { toggleStar(a, c); b.setAttribute("aria-pressed", String(isFav(a, c))); }
  else if (act === "sale") { history.replaceState(null, "", location.pathname); shutCar(); goSale(a.id); }
  else if (act === "copy") navigator.clipboard.writeText(c.vin).then(() => toast("VIN copied"), () => toast(c.vin));
  else if (act === "share") {
    const url = `${location.origin}${location.pathname}#car=${encodeURIComponent(lotKey(a, c))}`, text = `${c.year || c.listYear || ""} ${c.make || c.listMake || ""} ${c.model || ""}, lot ${c.n}, ${a.borough} ${shortDate(a)}`;
    try { if (navigator.share) await navigator.share({ title: text, text, url }); else { await navigator.clipboard.writeText(url); toast("Link copied"); } } catch (err) {}
  } else if (b.dataset.res) {
    const o = recW(a, c); o.r = o.r === b.dataset.res ? "" : b.dataset.res; put("notes", saved); keep();
    for (const n of $("report").querySelectorAll("[data-res]")) n.setAttribute("aria-pressed", String(o.r === n.dataset.res));
  }
});
$("report").addEventListener("input", e => {
  if (!CUR) return;
  const { a, c } = CUR, f = e.target.dataset.f, o = recW(a, c);
  if (e.target.dataset.tick) {
    const ks = new Set((o.k || "").split(",").filter(Boolean));
    if (e.target.checked) ks.add(e.target.dataset.tick); else ks.delete(e.target.dataset.tick);
    o.k = [...ks].join(","); put("notes", saved); return;
  }
  if (!f) return;
  o[f] = e.target.value; put("notes", saved); keep();
  for (const i of $("report").querySelectorAll(`[data-f="${f}"]`)) if (i !== e.target) i.value = e.target.value;
  if ("mvx".includes(f)) {
    $("planOut").innerHTML = planHTML(a, c); $("barOut").innerHTML = barOut(a, c);
    const rows = compRows(a, c);
    if (f === "m" && $("cmpChart") && rows.length) $("cmpChart").innerHTML = compChart(rows, c.est, money(o.m));
  }
});
document.addEventListener("keydown", e => {
  if (e.key === "Escape") { if (!$("sheet").hidden) closeSheet(); else if (CUR) closeCar(); return; }
  if (!CUR || /INPUT|TEXTAREA|SELECT/.test(e.target.tagName)) {} else if (e.key === "ArrowLeft") moveCar(-1); else if (e.key === "ArrowRight") moveCar(1);
  if (e.key !== "Tab") return;
  const box = !$("sheet").hidden ? $("sheet") : CUR ? $("report") : null;      // keep Tab inside the open layer
  if (!box) return;
  const fs = [...box.querySelectorAll("button:not([disabled]),a[href],input,textarea,summary")].filter(n => n.offsetParent);
  if (!fs.length) return;
  const first = fs[0], last = fs[fs.length - 1];
  if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
  else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
});

// ---------- sheets ----------
let sheetBack = null;
function openSheet(title, html) {
  sheetBack = document.activeElement;
  $("sheet").innerHTML = `<div class="sheet-in" tabindex="-1" role="dialog" aria-modal="true" aria-label="${esc(title)}"><div class="sheet-h"><h2>${esc(title)}</h2><button type="button" class="ib" data-shut="1" aria-label="Close">${ICON.x}</button></div><div class="sheet-b">${html}</div></div>`;
  $("sheet").hidden = false; document.body.classList.add("lock");
  $("sheet").firstElementChild.focus({ preventScroll: true });
}
function closeSheet() {
  const g = $("guide"), home = $("guideHome");
  if (g && home && !home.contains(g)) home.appendChild(g);
  $("sheet").hidden = true; $("sheet").innerHTML = "";
  if (!CUR) document.body.classList.remove("lock");
  if (sheetBack && document.contains(sheetBack)) sheetBack.focus({ preventScroll: true });
}
$("sheet").addEventListener("click", e => {
  if (e.target === $("sheet") || e.target.closest("[data-shut]")) { closeSheet(); return; }
  const g = e.target.closest("[data-go]");
  if (g) { closeSheet(); goSale(g.dataset.go); }
});
function openGuide(at) {
  openSheet("Guide", "");
  $("sheet").querySelector(".sheet-b").appendChild($("guide"));                // the guide is part of the page, moved into the sheet and back
  if (at) for (const d of $("guide").querySelectorAll("details")) d.open = d.id === at;
}
let toastT = 0;
function toast(t) { const el = $("toast"); el.textContent = t; el.hidden = false; clearTimeout(toastT); toastT = setTimeout(() => { el.hidden = true; }, 2600); }
