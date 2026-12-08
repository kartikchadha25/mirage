// Mirage shell: sign-in, sidebar, and the screens around the Monday review.
// Uses helpers from app.js ($, esc, plural, api, RUN, CFG, renderDetail, renderAction, act, state, gapChip).

let WS = null;  // the AE's workspace from /api/workspace
const FIND = {
  accounts: new Set(), regions: new Set(["EMEA", "North America"]), functions: new Set(["Supply Chain"]),
  levels: new Set(["VP", "Director"]), extra: [], coResults: null, rows: null, search: null, busy: false,
  showAll: false, audienceName: "",
};
const VIEWS = {
  home: ["Home", ""],
  find: ["Find audiences", "Search ZoomInfo for supply chain buyers at multinational accounts"],
  accounts: ["Account review", "This week's ranked accounts, buying committees and drafts"],
  account: ["Account", ""],
  outreach: ["Outreach", "Drafts to review, what was sent, and what goes back to ZoomInfo"],
  activity: ["ZoomInfo activity", "Every ZoomInfo call in this session, and what it cost"],
  settings: ["Settings", "Seller profile, territory and data sources"],
};

// Which ZoomInfo capabilities this workspace uses, and where it hit a wall.
const FEATURES = [
  ["Company and contact search", "live", "free"],
  ["Scoops", "live", "free"],
  ["Recommended contacts", "live", "free"],
  ["Contact enrichment", "live", "paid"],
  ["Intent", "gap", "not in plan"],
  ["Job-change alerts", "gap", "R4"],
  ["Lookalike companies", "gap", "MCP only · R5"],
  ["AI account research", "gap", "MCP only · R1"],
  ["Audiences in ZoomInfo", "gap", "MCP only · R5"],
  ["Email sequences", "off", "not used"],
  ["Website visitors", "off", "not used"],
  ["Conversation intelligence", "off", "not used"],
];

// Sign-in (simulated) -------------------------------------------------------------------
const signedIn = () => sessionStorage.getItem("mirage.signedIn") === "1";
$("#signin-btn").addEventListener("click", () => { sessionStorage.setItem("mirage.signedIn", "1"); location.hash = "#/hub"; route(); });
$("#signout").addEventListener("click", () => { sessionStorage.removeItem("mirage.signedIn"); route(); });

// Router ------------------------------------------------------------------------------
async function route() {
  if (!signedIn()) {
    $("#signin").classList.remove("hidden"); $("#app").classList.add("hidden");
    return;
  }
  $("#signin").classList.add("hidden"); $("#app").classList.remove("hidden");
  const [name, param] = (location.hash.replace(/^#\/?/, "") || "hub").split("/");
  document.body.classList.toggle("in-hub", name === "hub");
  document.body.classList.toggle("in-mirage", name !== "hub");
  if (name === "hub") {
    const sub = HUB_VIEWS[param] ? param : "overview";
    document.querySelectorAll(".view").forEach((v) => v.classList.toggle("active", v.id === "view-hub"));
    document.querySelectorAll(".nav a").forEach((a) => a.classList.toggle("active", a.dataset.view === `hub-${sub}`));
    $("#page-title").textContent = HUB_VIEWS[sub][0];
    $("#page-sub").textContent = HUB_VIEWS[sub][1];
    document.title = sub === "overview" ? "Agent Hub · Meridian Supply" : `${HUB_VIEWS[sub][0]} · Agent Hub`;
    window.CURRENT = { view: "hub", param: sub };
    renderHub();
    await Promise.all([loadHub(), WS ? null : refreshWorkspace()]);
    renderHub();
    window.scrollTo(0, 0);
    return;
  }
  document.title = "Mirage · Meridian Supply";
  const view = VIEWS[name] ? name : "home";
  document.querySelectorAll(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${view}`));
  document.querySelectorAll(".nav a").forEach((a) => a.classList.toggle("active",
    a.dataset.view === view || (view === "account" && a.dataset.view === "accounts")));
  $("#page-title").textContent = VIEWS[view][0];
  $("#page-sub").textContent = VIEWS[view][1];
  window.CURRENT = { view, param };
  await refreshWorkspace();
  renderCurrent();
  window.scrollTo(0, 0);
}

async function refreshWorkspace() {
  try { WS = await api("/api/workspace"); } catch (e) { WS = WS || null; }
  // After a page reload, pick the latest review back up from the server.
  if (!RUN && WS && WS.latest_run) {
    try { RUN = await api(`/api/runs/${WS.latest_run}`); if (typeof render === "function") render(); } catch (e) { /* run expired */ }
  }
}

function renderCurrent() {
  const { view, param } = window.CURRENT || { view: "home" };
  if (view === "hub") { renderHub(); return; }
  renderSidebar();
  if (view === "home") renderHome();
  else if (view === "find") renderFind();
  else if (view === "account") renderAccountPage(param);
  else if (view === "outreach") renderOutreach();
  else if (view === "activity") renderActivity();
  else if (view === "settings") renderSettings();
}

window.onRunChanged = async () => { await refreshWorkspace(); renderCurrent(); };
window.addEventListener("hashchange", route);

function renderSidebar() {
  $("#feature-list").innerHTML = FEATURES.map(([n, k, t]) =>
    `<div class="feature"><span>${esc(n)}</span><span class="st ${k}">${esc(t)}</span></div>`).join("");
  const drafts = RUN ? openDrafts().length : 0;
  $("#nav-drafts").textContent = drafts || "";
}

// Shared bits ---------------------------------------------------------------------------
const go = (hash) => { location.hash = hash; };
const openDrafts = () => RUN ? RUN.accounts.flatMap((a) => a.actions.map((x) => ({ ...x, _account: a })))
  .filter((x) => x.kind === "outreach" && x.draft && !x.blocked_reason && !x.decision) : [];
const allCalls = () => [
  ...(RUN ? RUN.receipt.calls.map((c) => ({ ...c, source: "Account review" })) : []),
  ...(WS ? WS.receipt.calls.map((c) => ({ ...c, source: c.step })) : []),
];
const gapBox = (r, text) => `<div class="gapbox layer-only"><span class="lab">${esc(r)} · ZoomInfo gap</span><div>${esc(text)}</div></div>`;
const balance = () => {
  const b = WS && WS.balance;
  return b === null || b === undefined ? null : Math.round(b);
};
function weekday() {
  return new Date().toLocaleDateString("en-US", { weekday: "long", month: "long", day: "numeric" });
}

// Home ----------------------------------------------------------------------------------
function renderHome() {
  const book = WS ? WS.book : [];
  const byName = {};
  if (RUN) RUN.accounts.forEach((a) => { byName[a.account.account_id] = a; });
  const ranked = RUN ? RUN.accounts.filter((a) => a.rank).sort((x, y) => x.rank - y.rank) : [];
  const verifiedRun = RUN ? RUN.accounts.flatMap((a) => a.seats.map((s) => s.person).filter(Boolean)).filter((p) => p.state === "Verified").length : 0;
  const calls = allCalls();
  const paid = calls.filter((c) => c.credits_estimated > 0).length;
  const counted = calls.reduce((n, c) => n + (c.credits_charged || 0), 0);
  const notInPlan = [...new Set(calls.filter((c) => c.status === "not_in_plan").map((c) => c.tool))];
  const bal = balance();
  const preparing = !RUN && WS && WS.review_status === "running";
  if (preparing) pollReview();
  const shared = CFG.shared_demo && CFG.shared_demo.shared;
  const showGuide = shared && sessionStorage.getItem("mirage.guide") !== "hidden";
  const status = (a) => {
    const r = byName[a.account_id];
    if (!r) return `<span class="faint">${preparing ? "Reviewing…" : "Not reviewed yet"}</span>`;
    if (r.rank) return `<span class="chip flag">#${r.rank} this week</span>`;
    if (r.resolution === "Ambiguous") return `<span class="chip gap">Pick company · R7</span>`;
    return `<span class="faint">No strong signal</span>`;
  };
  $("#view-home").innerHTML = `
    <div class="hero"><h2>Good morning, Jordan</h2>
      <p>${esc(weekday())} · ${book.length} named accounts across EMEA and North America · ${CFG.mode === "live" ? "live ZoomInfo data" : "sample data"}</p></div>
    ${showGuide ? `<div class="card guide"><div class="guide-head"><h4>New here? Try it in three steps</h4>
        <button class="linkbtn" onclick="hideGuide()">Hide</button></div>
      <p class="muted">You're Jordan, an account executive at Meridian Supply (a made-up company) with 12 real target accounts. ${CFG.mode === "live" ? "Mirage runs on live ZoomInfo data." : "This copy runs on stand-in data shaped like ZoomInfo's."}</p>
      <div class="guide-steps">
        <div class="gstep"><span class="num">1</span><div><div class="what">Account review</div><div class="why">This week's ranked accounts, who's in each buying committee, and outreach drafts. ${preparing ? "Being prepared now, about a minute." : ""}</div>
          <button class="primary" onclick="go('#/accounts')">Open review</button></div></div>
        <div class="gstep"><span class="num">2</span><div><div class="what">Find audiences</div><div class="why">Search ZoomInfo for supply chain leaders by region. Search is free.</div>
          <button class="zi-btn" onclick="presetFind(['EMEA'])">Find in EMEA</button></div></div>
        <div class="gstep"><span class="num">3</span><div><div class="what">Outreach</div><div class="why">Approve or hold each draft. Every draft cites the ZoomInfo record behind it. Sending is simulated.</div>
          <button onclick="go('#/outreach')">Outreach</button></div></div>
      </div>
      <p class="faint small">Red <b>ZoomInfo</b> tags mark data from a ZoomInfo call. Dashed <b>R1–R7</b> tags mark gaps, explained in <a href="https://github.com/kartikchadha25/mirage/blob/main/zoominfo-improvements.md" target="_blank" rel="noopener">zoominfo-improvements.md</a>.</p>
    </div>` : ""}
    <div class="tiles">
      <div class="tile"><span class="l">This week's review</span><span class="v">${RUN ? `${RUN.metrics.ranked} of ${RUN.metrics.accounts_in_book}` : preparing ? "Preparing…" : "Not run"}</span><span class="s">${RUN ? "accounts worth a move" : preparing ? "running on live ZoomInfo data, about a minute" : "takes 1–2 minutes"}</span></div>
      <div class="tile"><span class="l">Drafts waiting</span><span class="v">${openDrafts().length}</span><span class="s">verified people only</span></div>
      <div class="tile"><span class="l">People verified</span><span class="v">${verifiedRun + (WS ? WS.verified : 0)}</span><span class="s">still at the company, email matches</span></div>
      <div class="tile zi"><span class="l">ZoomInfo credits</span><span class="v">${bal !== null ? bal.toLocaleString() : "–"}</span><span class="s">${bal !== null ? `left on the account · ${counted} counted this session` : `${counted} counted this session`}</span></div>
    </div>
    <div class="grid-2" style="margin-top:16px">
      <div class="stack">
        <div class="card"><h4>Start here</h4>
          <div class="start"><div><div class="what">Run this week's account review</div><div class="why">Ranks your book on ZoomInfo Scoops and new leaders, fills each buying committee, verifies people, drafts outreach.</div></div>
            <button class="primary" onclick="go('#/accounts')">Open review</button></div>
          <div class="start"><div><div class="what">Find supply chain leaders in EMEA</div><div class="why">VPs and directors in supply chain and logistics at your multinational accounts. Search is free.</div></div>
            <button class="zi-btn" onclick="presetFind(['EMEA'])">Find in EMEA</button></div>
          <div class="start"><div><div class="what">Find supply chain leaders in North America</div><div class="why">Same search across the US, Canada and Mexico.</div></div>
            <button class="zi-btn" onclick="presetFind(['North America'])">Find in North America</button></div>
          <div class="start"><div><div class="what">Review drafts</div><div class="why">Every draft cites the ZoomInfo evidence behind it. Nothing is sent without your approval.</div></div>
            <button onclick="go('#/outreach')">Outreach</button></div>
        </div>
        <div class="card"><h4>Your book</h4>
          <div class="book-row head"><span>Account</span><span>Last touch (CRM)</span><span>This week</span></div>
          ${book.map((a) => `<div class="book-row"><span>${esc(a.name)} <span class="faint">${esc(a.domain || "no website")}</span></span><span>${esc(a.last_touch || "–")}</span><span>${status(a)}</span></div>`).join("")}
        </div>
      </div>
      <div class="stack">
        <div class="card"><h4>What changed this week</h4>
          ${ranked.length ? ranked.map((a) => `<div class="changed"><div class="n">${esc(a.account.name)} <span class="chip zi layer-only">${esc(a.zoominfo_used.slice(0, 2).join(", ") || "ZoomInfo")}</span></div>
            <div class="muted">${esc(a.headline)}</div><button class="linkbtn" onclick="go('#/account/${a.account.account_id}')">Open account</button></div>`).join("")
            : preparing ? `<div class="muted"><span class="spinner"></span> Preparing today's review: matching the 12 accounts in ZoomInfo, reading Scoops and new leaders, and filling buying committees. This page updates on its own in about a minute.</div>`
            : `<div class="muted">Run the review to see which accounts changed: new Scoops, new leaders and champion moves from ZoomInfo.</div>`}
        </div>
        <div class="card"><h4>ZoomInfo in this workspace</h4>
          <div class="kv">
            <span class="k">Calls this session</span><span><b>${calls.length}</b> · ${calls.length - paid} free, ${paid} paid</span>
            <span class="k">Not in your plan</span><span>${notInPlan.length ? notInPlan.map((t) => `<span class="chip gap">${esc(t)}</span>`).join("") : `<span class="faint">${calls.length ? "none hit" : "–"}</span>`}</span>
            <span class="k">Job-change alerts</span><span><span class="chip gap">R4</span> not available: Mirage checks known contacts by name each week</span>
          </div>
          <div style="margin-top:10px"><button class="linkbtn" onclick="go('#/activity')">See every call</button></div>
        </div>
      </div>
    </div>`;
}

let REVIEW_POLL = null;
function pollReview() {
  if (REVIEW_POLL) return;
  REVIEW_POLL = setTimeout(async () => {
    REVIEW_POLL = null;
    await refreshWorkspace();
    if ((window.CURRENT || {}).view === "home") renderCurrent();
  }, 4000);
}

function hideGuide() { sessionStorage.setItem("mirage.guide", "hidden"); renderHome(); }

function presetFind(regions, accountIds) {
  FIND.regions = new Set(regions);
  if (accountIds) FIND.accounts = new Set(accountIds);
  FIND.rows = null; FIND.search = null;
  go("#/find");
}

// Find audiences ---------------------------------------------------------------------------
function defaultFindAccounts() {
  if (FIND.accounts.size || !WS) return;
  const want = ["Procter & Gamble", "Unilever", "Kimberly-Clark"];
  WS.book.filter((a) => want.includes(a.name)).forEach((a) => FIND.accounts.add(a.account_id));
}

function toggleSet(set, v) { set.has(v) ? set.delete(v) : set.add(v); renderFind(); }

function renderFind() {
  if (!WS) { $("#view-find").innerHTML = `<div class="empty-state">Loading…</div>`; return; }
  defaultFindAccounts();
  const tg = (set, vals, key) => `<div class="toggles">${vals.map((v) =>
    `<button class="toggle ${set.has(v) ? "on" : ""}" onclick="toggleSet(FIND.${key}, ${esc(JSON.stringify(v))})">${esc(v)}</button>`).join("")}</div>`;
  const picks = WS.book.map((a) => `<div class="acct-pick ${FIND.accounts.has(a.account_id) ? "on" : ""}" onclick="toggleSet(FIND.accounts, '${a.account_id}')">${esc(a.name)}</div>`).join("");
  const extra = FIND.extra.map((c, i) => `<span class="chip flag">${esc(c.name)} · ${esc(c.country || "")} <a href="javascript:removeExtra(${i})" style="color:#fff">×</a></span>`).join("");
  const coRes = FIND.coResults ? (FIND.coResults.companies.length
    ? `<div class="co-results">${FIND.coResults.companies.map((c, i) => `<div class="co-result"><span><b>${esc(c.name)}</b> · ${esc(c.domain || "no website")} <span class="muted">· ${esc([c.city, c.country].filter(Boolean).join(", "))}${c.employees ? " · " + Number(c.employees).toLocaleString() + " employees" : ""}</span></span>
        <button onclick="addExtra(${i})">Add</button></div>`).join("")}</div>`
    : `<div class="muted" style="margin-top:6px">No companies found.</div>`) : "";
  const nTargets = FIND.accounts.size + FIND.extra.length;
  $("#view-find").innerHTML = `
    <div class="view-head"><span class="powered">● Powered by ZoomInfo</span>
      <span class="muted-light">Search is free. Verifying a person costs 1 credit and runs only when you click it.</span></div>
    <div class="card" style="margin-top:12px">
      <div class="filters">
        <div><h4>Region</h4>${tg(FIND.regions, WS.regions, "regions")}</div>
        <div><h4>Function</h4>${tg(FIND.functions, WS.functions, "functions")}</div>
        <div><h4>Seniority</h4>${tg(FIND.levels, WS.levels, "levels")}</div>
      </div>
      <h4>Companies from your book</h4>
      <div class="acct-picks">${picks}</div>
      <h4>Other companies</h4>
      <div>${extra || `<span class="faint">Add any company ZoomInfo knows, for example a European subsidiary.</span>`}</div>
      <form class="add-co" onsubmit="event.preventDefault(); searchCompanies()">
        <input id="co-name" type="text" placeholder="Company name, e.g. Nestlé or Unilever" autocomplete="off">
        <button type="submit">Search companies</button>
      </form>
      ${coRes}
      <div class="find-bar">
        <span class="muted">${nTargets} ${nTargets === 1 ? "company" : "companies"} · ${[...FIND.regions].join(" + ") || "no region"} · ${[...FIND.functions].join(", ")} · ${[...FIND.levels].join(", ")}</span>
        <button class="zi-btn" ${FIND.busy || !nTargets ? "disabled" : ""} onclick="runFind()">${FIND.busy ? "Searching ZoomInfo…" : "Search ZoomInfo · free"}</button>
      </div>
    </div>
    ${renderFindResults()}
    <div class="section-title">More in ZoomInfo <span class="note">Not reachable from this app. Each one is a finding in the improvements note.</span></div>
    <div class="mcp-tiles">
      <div class="mcp-tile"><div class="h"><span>Lookalike companies</span><span class="chip gap">R5</span></div>
        <p>ZoomInfo's MCP has find_similar_companies. Tested on Dec 6: it returns a similarity score, drifts after the top 5, and can't exclude accounts you already own. I tested it through the MCP. The app can't call it live: the MCP refuses the app's API key (403) and accepts only a person's sign-in (R5).</p></div>
      <div class="mcp-tile"><div class="h"><span>Audiences in ZoomInfo</span><span class="chip gap">R5</span></div>
        <p>The MCP can save audiences to your ZoomInfo org; the REST API this app uses can't. Mirage saves audiences in this session, and writing to your org would need your approval each time.</p></div>
      <div class="mcp-tile"><div class="h"><span>AI account research</span><span class="chip gap">R1</span></div>
        <p>In 5 of 5 briefs tested, ZoomInfo's research missed or contradicted ZoomInfo's own Scoops. Mirage builds "why now" from Scoops it can cite. See an account's page for the side-by-side.</p></div>
    </div>`;
  if (FIND.focusCo) { const el = $("#co-name"); if (el) el.focus(); FIND.focusCo = false; }
}

function renderFindResults() {
  if (FIND.busy && !FIND.rows) return `<div class="progress-card" style="margin-top:16px"><div class="empty-title">Searching ZoomInfo…</div><div class="empty-body">One free search per company and region.</div></div>`;
  if (!FIND.rows) return "";
  const rows = FIND.rows;
  const s = FIND.search || {};
  const byRegion = {};
  rows.forEach((r) => (r.regions || [r.region]).forEach((g) => { byRegion[g] = (byRegion[g] || 0) + 1; }));
  const withEmail = rows.filter((r) => r.has_email).length;
  const shown = FIND.showAll ? rows : rows.slice(0, 40);
  const action = (r) => {
    const v = r.verification;
    if (v) return `<div class="verified-cell">${state(v.state)} <span class="mono">${esc(v.email || "")}</span>
      <div class="muted">${esc(v.state === "Verified" ? (v.next_step !== "Ready to draft" ? v.next_step : v.within_eu ? "EU contact: check the consent basis before emailing" : "Can be emailed") : v.reason)}</div></div>`;
    if (r.in_review) return `<span class="chip plain">In this week's review</span>`;
    if (r.has_email === false) return `<button disabled title="ZoomInfo's search says there's no email, so a credit would buy nothing to send to">No email on file</button>`;
    return `<button class="zi-btn" onclick="verifyPerson('${esc(r.person_id)}')">Verify · 1 credit</button>`;
  };
  return `
    <div class="section-title">${plural(rows.length, "person", "people")} found
      <span class="note">${Object.entries(byRegion).map(([k, v]) => `${esc(k)} ${v}`).join(" · ")} · ${withEmail} with an email on file · at ${esc((s.companies || []).join(", "))}</span></div>
    ${(s.notes || []).length ? `<div class="gapbox layer-only" style="margin-bottom:10px"><span class="lab">R7 · ZoomInfo gap</span><div>${s.notes.map(esc).join("<br>")}</div></div>` : ""}
    <div class="card">
      <table class="t">
        <tr><th>Person</th><th>Title</th><th>Company</th><th>Region</th><th>Email on file</th><th class="num">Accuracy</th><th>Next step</th></tr>
        ${shown.map((r) => `<tr><td><b>${esc(r.name)}</b></td><td>${esc(r.title)}</td><td>${esc(r.company)}</td><td>${esc(r.region)}</td>
          <td>${r.has_email === true ? "Yes" : r.has_email === false ? "No" : "–"}</td><td class="num">${r.accuracy ?? "–"}</td><td>${action(r)}</td></tr>`).join("")}
      </table>
      ${rows.length > shown.length ? `<div style="margin-top:8px"><button class="linkbtn" onclick="FIND.showAll=true; renderFind()">Show all ${rows.length}</button></div>` : ""}
      <form class="find-bar" onsubmit="event.preventDefault(); saveAudience()">
        <span class="muted">Save these ${plural(rows.length, "person", "people")} as an audience for outreach.</span>
        <span style="display:flex; gap:8px"><input id="aud-name" type="text" value="${esc(FIND.audienceName || defaultAudienceName())}" style="width:300px">
        <button class="primary" type="submit">Save audience</button></span>
      </form>
    </div>
    <div class="grid-3" style="margin-top:12px">
      ${gapBox("R5", `Search doesn't return a person's country, department or seniority, so Mirage labels each row with the filter that found it.${s.region_overlap ? ` ${plural(s.region_overlap, "person", "people")} came back under more than one region filter, and the response can't say which is right.` : ""}`)}
      ${gapBox("R6", "Search gives an accuracy score and an email flag but no consent basis. Mirage checks EU contacts again after Verify.")}
      ${gapBox("R3", "No price before Verify: the 1 credit is Mirage's estimate. The activity screen reads the real balance.")}
    </div>
    ${WS.audiences.length ? `<div class="section-title">Saved audiences</div><div class="card"><table class="t"><tr><th>Name</th><th>People</th><th>Regions</th><th>Companies</th><th>Saved</th></tr>
      ${WS.audiences.map((a) => `<tr><td><b>${esc(a.name)}</b></td><td>${a.count}</td><td>${esc(a.regions.join(", "))}</td><td>${esc(a.companies.join(", "))}</td><td>${esc(a.created)}</td></tr>`).join("")}</table>
      <div class="muted" style="margin-top:6px">Saved in this session only. ZoomInfo's terms bar caching its data, so nothing is written to disk.</div></div>` : ""}`;
}

const defaultAudienceName = () => `${[...FIND.regions].join(" + ")} ${[...FIND.functions].join(" & ").toLowerCase()} leaders`;

async function runFind() {
  FIND.busy = true; FIND.rows = null; FIND.showAll = false; renderFind();
  try {
    const out = await api("/api/find/contacts", {
      account_ids: [...FIND.accounts], companies: FIND.extra.map((c) => ({ company_id: c.id, name: c.name, domain: c.domain })),
      regions: [...FIND.regions], functions: [...FIND.functions], levels: [...FIND.levels],
    });
    FIND.rows = out.rows; FIND.search = out.search;
  } catch (e) { alert(e.message); }
  FIND.busy = false;
  await refreshWorkspace(); renderFind(); renderSidebar();
}

async function searchCompanies() {
  const name = $("#co-name").value.trim();
  if (!name) return;
  try { FIND.coResults = await api("/api/find/companies", { name }); } catch (e) { alert(e.message); }
  FIND.focusCo = true;
  await refreshWorkspace(); renderFind();
}

function addExtra(i) {
  const c = FIND.coResults.companies[i];
  if (!FIND.extra.some((x) => x.id === c.id)) FIND.extra.push(c);
  FIND.coResults = null; renderFind();
}
function removeExtra(i) { FIND.extra.splice(i, 1); renderFind(); }

async function verifyPerson(id) {
  try {
    const out = await api("/api/find/verify", { person_id: id });
    FIND.rows = FIND.rows.map((r) => (r.person_id === id ? out.row : r));
  } catch (e) { alert(e.message); }
  await refreshWorkspace(); renderFind();
}

async function saveAudience() {
  FIND.audienceName = $("#aud-name").value;
  try { await api("/api/audiences", { name: FIND.audienceName, person_ids: FIND.rows.map((r) => r.person_id) }); }
  catch (e) { alert(e.message); }
  await refreshWorkspace(); renderFind();
}

// Account page ------------------------------------------------------------------------------
function renderAccountPage(id) {
  const el = $("#view-account");
  const a = RUN && RUN.accounts.find((x) => x.account.account_id === id);
  if (!a) {
    el.innerHTML = `<a class="back" href="#/accounts">← Account review</a><div class="empty-state" style="margin-top:12px">Run this week's review first. The account page is built from that run.</div>`;
    return;
  }
  $("#page-title").textContent = a.account.name;
  $("#page-sub").textContent = a.rank ? `#${a.rank} this week · ${a.headline}` : a.headline;
  const co = a.company;
  const checks = (WS && WS.research_checks && WS.research_checks.accounts[a.account.name]) || null;
  const r1 = checks
    ? `<table class="r1"><tr><th>ZoomInfo AI research said</th><th>ZoomInfo's own records show</th></tr>
        ${checks.map((c) => `<tr><td class="said">${esc(c.research_said)}</td><td>${esc(c.scoops_show)}</td></tr>`).join("")}</table>
       <div class="faint" style="margin-top:6px">From a test of ZoomInfo's account_research on ${esc(WS.research_checks.tested_on)}, through the MCP. Recorded, not live: the MCP refuses this app's API key and accepts only a person's sign-in (R5).</div>`
    : `<div class="muted">Not tested for this account. Across the 5 briefs tested, all 5 missed or contradicted ZoomInfo's own Scoops, so Mirage builds "why now" from Scoops it can cite.</div>`;
  el.innerHTML = `
    <a class="back" href="#/accounts">← Account review</a>
    <div class="grid-2" style="margin-top:12px">
      <div class="card">${renderDetail(a).replace('class="detail"', 'class="detail" style="padding-left:0"')}</div>
      <div class="stack">
        <div class="card"><h4>ZoomInfo record</h4>
          ${co ? `<div class="kv"><span class="k">Company</span><span>${esc(co.name)} <span class="chip zi">ZoomInfo</span></span>
            <span class="k">Website</span><span>${esc(co.domain || "–")}</span>
            <span class="k">Matched how</span><span>${esc(a.resolution)}${co.score ? ` · Mirage's match score ${esc(co.score)}` : ""}</span>
            <span class="k">Used this week</span><span>${a.zoominfo_used.map((u) => `<span class="chip zi">${esc(u)}</span>`).join("") || "–"}</span></div>`
          : `<div class="muted">${esc(a.headline)}</div>`}
          <div style="margin-top:12px"><button class="zi-btn" onclick="presetFind(['EMEA','North America'], ['${a.account.account_id}'])">Find more supply chain people here</button></div>
        </div>
        <div class="card"><h4>AI research vs ZoomInfo's own Scoops <span class="chip gap">R1</span></h4>${r1}</div>
        ${a.gaps.length ? `<div class="card layer-only"><h4>Where ZoomInfo fell short on this account</h4>${a.gaps.map(gapChip).join("")}</div>` : ""}
      </div>
    </div>`;
}

// Outreach ------------------------------------------------------------------------------------
function renderOutreach() {
  const el = $("#view-outreach");
  const drafts = RUN ? RUN.accounts.flatMap((a) => a.actions.filter((x) => x.kind === "outreach" && x.draft && !x.blocked_reason).map((x) => ({ x, a }))) : [];
  const sentIds = new Set(RUN ? RUN.sent_action_ids || [] : []);
  const approved = drafts.filter(({ x }) => x.decision === "approved" && !sentIds.has(x.action_id)).length;
  const byAccount = {};
  drafts.forEach(({ x, a }) => { (byAccount[a.account.name] = byAccount[a.account.name] || []).push(x); });
  const outcome = (o) => o === "BOUNCED" ? `<span class="chip gap">Bounced → record for ZoomInfo</span>` : o === "WRONG_PERSON" ? `<span class="chip gap">Wrong person → record for ZoomInfo</span>` : `<span class="chip plain">${esc(o.toLowerCase())}</span>`;
  const corr = RUN ? RUN.corrections : [];
  el.innerHTML = `
    <div class="grid-2">
      <div class="stack">
        <div class="section-title">Drafts <span class="note">${drafts.length ? `${plural(drafts.length, "draft")} from this week's review · each cites its ZoomInfo evidence` : ""}</span></div>
        ${RUN ? (drafts.length ? Object.entries(byAccount).map(([n, xs]) => `<div class="card"><h4>${esc(n)}</h4>${xs.map(renderAction).join("")}</div>`).join("")
          : `<div class="empty-state">No drafts. Only verified people get one.</div>`)
          : `<div class="empty-state"><div class="empty-title">No drafts yet</div><div class="empty-body">Run this week's review. Drafts are written only for people ZoomInfo verified.</div><div style="margin-top:12px"><button class="primary" onclick="go('#/accounts')">Open review</button></div></div>`}
        ${RUN ? `<div class="sendbar"><span class="txt">${approved ? `${plural(approved, "draft")} approved.` : "Approve drafts, then send."} Sending is simulated: no email leaves this app.</span>
          <button class="primary" ${approved ? "" : "disabled"} onclick="act('close-loop')">Send ${approved || ""} approved</button></div>` : ""}
      </div>
      <div class="stack">
        <div class="section-title">Sent this session</div>
        <div class="card">${SENT_LOG.length ? `<table class="t"><tr><th>Person</th><th>Account</th><th>Outcome (simulated)</th></tr>
          ${SENT_LOG.map((s) => `<tr><td>${esc(s.person)}</td><td>${esc(s.account)}</td><td>${outcome(s.outcome)}</td></tr>`).join("")}</table>` : `<div class="muted">Nothing sent yet.</div>`}</div>
        <div class="section-title">Records for ZoomInfo <span class="chip gap">R6</span></div>
        <div class="card">${corr.length ? `<table class="t"><tr><th>Outcome</th><th>Field</th><th>Why</th></tr>
          ${corr.map((c) => `<tr><td><b>${esc(c.outcome_code)}</b></td><td>${esc(c.field)}</td><td class="muted">${esc(c.evidence)}</td></tr>`).join("")}</table>
          <div class="faint" style="margin-top:6px">Bounces and wrong-person replies become correction records. ZoomInfo's Submit Feedback takes free text only and returns no ticket ID.</div>`
          : `<div class="muted">None yet. A bounce or a conflicting email domain becomes a correction record here.</div>`}</div>
        <div class="section-title">Previously contacted <span class="note">from your CRM (CSV stand-in)</span></div>
        <div class="card"><table class="t"><tr><th>Account</th><th>Last touch</th></tr>
          ${(WS ? WS.book : []).filter((a) => a.last_touch).sort((x, y) => y.last_touch.localeCompare(x.last_touch)).map((a) => `<tr><td>${esc(a.name)}</td><td>${esc(a.last_touch)}</td></tr>`).join("")}</table></div>
      </div>
    </div>`;
}

// ZoomInfo activity ------------------------------------------------------------------------------
function renderActivity() {
  const calls = allCalls();
  const paid = calls.filter((c) => c.credits_estimated > 0);
  const counted = calls.reduce((n, c) => n + (c.credits_charged || 0), 0);
  const bal = balance();
  const z = RUN && RUN.receipt.zoominfo_balance;
  const notInPlan = calls.filter((c) => c.status === "not_in_plan");
  $("#view-activity").innerHTML = `
    <div class="tiles">
      <div class="tile zi"><span class="l">ZoomInfo calls</span><span class="v">${calls.length}</span><span class="s">${calls.length - paid.length} free · ${paid.length} paid</span></div>
      <div class="tile"><span class="l">Credits Mirage counted</span><span class="v">${counted}</span><span class="s">its estimate or the balance change, whichever is larger</span></div>
      <div class="tile zi"><span class="l">ZoomInfo balance</span><span class="v">${bal !== null ? bal.toLocaleString() : "–"}</span><span class="s">${z && z.charged !== null && z.charged !== undefined ? `review moved it ${Math.round(z.start)} → ${Math.round(z.now)}` : CFG.mode === "live" ? "read from each response's header" : "sample data has no balance"}</span></div>
      <div class="tile"><span class="l">Not in your plan</span><span class="v">${notInPlan.length}</span><span class="s">${esc([...new Set(notInPlan.map((c) => c.tool))].join(", ") || "none hit")}</span></div>
    </div>
    <div class="grid-3" style="margin-top:12px">
      ${gapBox("R3", "ZoomInfo returns no cost per call. Mirage estimates before each paid call and reads the balance header after, which runs one call behind.")}
      ${gapBox("R5", "Requesting a token revokes the app's previous one, so the review, Find audiences and the assistant share one client.")}
      ${gapBox("R4", "No change feed on this plan: the review polls Scoops and searches known contacts by name every week.")}
    </div>
    <div class="section-title">Every call</div>
    <div class="card">${calls.length ? `<table class="t"><tr><th>Where</th><th>Step</th><th>Tool</th><th>Request</th><th>Status</th><th class="num">Est.</th><th class="num">Counted</th><th class="num">ms</th></tr>
      ${calls.map((c) => `<tr><td>${esc(c.source)}</td><td>${esc(c.step)}</td><td class="mono tool">${esc(c.tool)}</td><td>${esc(c.request)}</td>
        <td>${c.status === "ok" ? "ok" : `<span class="chip gap">${esc(c.status.replace(/_/g, " "))}</span>`}</td><td class="num">${c.credits_estimated}</td><td class="num">${c.credits_charged}</td><td class="num">${c.latency_ms ?? ""}</td></tr>`).join("")}</table>`
      : `<div class="muted">No calls yet. Run the review or search in Find audiences.</div>`}</div>`;
}

// Settings ----------------------------------------------------------------------------------------
function renderSettings() {
  const s = WS ? WS.seller : {};
  $("#view-settings").innerHTML = `
    <div class="grid-2">
      <div class="card"><h4>Seller profile</h4>
        <div class="kv">
          <span class="k">Company</span><span>${esc(s.company)} <span class="faint">(made up for this case)</span></span>
          <span class="k">What it sells</span><span>${esc(s.product)}</span>
          <span class="k">Scoop topics</span><span>${(s.scoop_topic_ids || []).map((t) => `<span class="chip zi">${esc(t)}</span>`).join("")}<div class="faint">${esc(s._scoop_topics_note || "")}</div></span>
          <span class="k">Signal window</span><span>${esc(s.signal_window_days)} days</span>
          <span class="k">Accounts ranked per week</span><span>${esc(s.top_k_accounts)}</span>
        </div>
        <div style="margin-top:12px">${gapBox("R2", "ZoomInfo's own GTM context was filled in for this seller on Dec 6 and didn't change its results, so Mirage keeps this profile and passes the Scoop topics itself.")}</div>
      </div>
      <div class="card"><h4>Territory and data</h4>
        <div class="kv">
          <span class="k">Territory</span><span>EMEA and North America · ${WS ? WS.book.length : "–"} named accounts</span>
          <span class="k">ZoomInfo data</span><span>${CFG.mode === "live" ? "Live REST API (OAuth client credentials)" : "Stand-in: sample data shaped like ZoomInfo's"}</span>
          <span class="k">Drafts written by</span><span>${CFG.writer === "claude" ? "AI model" : "Template (no AI key)"}</span>
          <span class="k">Default credit budget</span><span>${esc(CFG.budget)} per review</span>
          <span class="k">CRM</span><span>CSV files in, a JSON diff out (simulated)</span>
          <span class="k">Email sending</span><span>Simulated</span>
          <span class="k">Keys</span><span>Read from .env on the server. Never shown or stored here.</span>
        </div>
      </div>
    </div>`;
}

// Boot ---------------------------------------------------------------------------------------------
(async function boot() {
  await init();
  route();
})();
