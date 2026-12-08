// Agent Hub: the console Meridian's revenue operations leader uses to run every GTM agent through ZoomInfo.
// Uses helpers from app.js and views.js ($, esc, plural, api, CFG, go).

let HUB = null, HUB_BUSY = "", HUB_ERR = "";
const HUB_FILTER = { agent: "", verdict: "" };
const DECIDE_FORM = { name: "", domain: "" };
let HUB_POLL = null;

const HUB_VIEWS = {
  overview: ["Agent Hub", "Every GTM agent Meridian runs on ZoomInfo, in one place"],
  agents: ["Agents and policies", "Who each agent is, what it may do, and every action it proposed"],
  decisions: ["Decisions", "One call: should we act on this account, with whom, and why"],
  truth: ["Truth network", "What your agents learned, sent back to ZoomInfo's records"],
  exchange: ["Buyer exchange", "Buyers' agents post what they need, and yours answers"],
  billing: ["Usage and billing", "What each agent spent, and what it would cost if you paid for outcomes"],
};
const BETS = {
  decisions: [1, "Decisions as a product"],
  agents: [2, "Control plane for GTM agents"],
  truth: [3, "Agent truth network"],
  exchange: [4, "Buyer exchange"],
  billing: ["", "Pricing on outcomes"],
};

const betTag = (key) => {
  const [n, t] = BETS[key];
  return `<span class="chip bet layer-only">${n ? `Bet ${n} · ` : ""}${esc(t)}</span>`;
};
const simTag = (t = "Simulated") => `<span class="chip sim" title="Needs ZoomInfo's side to be real. Shown with made-up or derived values.">${esc(t)}</span>`;
const liveTag = (t) => `<span class="chip zi">${esc(t || (CFG.mode === "live" ? "Live ZoomInfo" : "ZoomInfo stand-in"))}</span>`;
const verdict = (v) => `<span class="verdict ${esc(v)}">${esc(v)}</span>`;
const agentName = (id) => ((HUB && HUB.agents.find((a) => a.agent_id === id)) || {}).name || id;
const POLICY_NAME = (id) => ((HUB && HUB.policies.find((p) => p.policy_id === id)) || {}).name || "";

async function loadHub() {
  try { HUB = await api("/api/hub"); HUB_ERR = ""; } catch (e) { HUB_ERR = e.message; }
  if (HUB && !HUB.ran && HUB.review_status === "running") pollHub();
}

function pollHub() {
  if (HUB_POLL) return;
  HUB_POLL = setInterval(async () => {
    await loadHub();
    if (HUB && (HUB.ran || HUB.review_status !== "running")) { clearInterval(HUB_POLL); HUB_POLL = null; }
    if (window.CURRENT && window.CURRENT.view === "hub") renderHub();
  }, 4000);
}

async function hubPost(path, body = {}, busy = "") {
  HUB_BUSY = busy; renderHub();
  try { HUB = await api(path, body); HUB_ERR = ""; } catch (e) { alert(e.message); }
  HUB_BUSY = ""; renderHub();
}

const runAgents = () => hubPost("/api/hub/run", {}, "run");
const sendAllowed = () => hubPost("/api/hub/send", {}, "send");
const acceptRequest = (id) => hubPost("/api/hub/exchange/accept", { request_id: id }, "accept");
const setPolicy = (id, enabled) => hubPost("/api/hub/policy", { policy_id: id, enabled }, "policy");
const setWindow = (v) => hubPost("/api/hub/policy", { policy_id: "collision", window_days: Number(v) }, "policy");
function decideCompany(name, domain = "", companyId = "") {
  DECIDE_FORM.name = name; DECIDE_FORM.domain = domain;
  if (!name.trim()) return;
  hubPost("/api/hub/decide", { name, domain, company_id: companyId }, "decide");
}
function submitDecide(e) {
  e.preventDefault();
  decideCompany($("#dec-name").value, $("#dec-domain").value);
}
function filterAudit(key, v) { HUB_FILTER[key] = v; renderHub(); }

function renderHub() {
  const sub = (window.CURRENT && window.CURRENT.param) || "overview";
  const el = $("#view-hub");
  if (!HUB) {
    el.innerHTML = HUB_ERR ? `<div class="card"><h4>The hub couldn't load</h4><p class="muted">${esc(HUB_ERR)}</p></div>`
      : `<div class="card"><span class="spinner"></span> Loading the hub…</div>`;
    return;
  }
  const views = { overview: hubOverview, agents: hubAgents, decisions: hubDecisions, truth: hubTruth,
                  exchange: hubExchange, billing: hubBilling };
  el.innerHTML = (views[sub] || hubOverview)();
}

function notRunCard() {
  if (HUB.ran) return "";
  const preparing = HUB.review_status === "running" || HUB_BUSY === "run";
  return `<div class="card run-card">
    <div><h4>${preparing ? "Running Meridian's agents…" : "Run today's agents"}</h4>
    <p class="muted">${preparing
      ? `<span class="spinner"></span> The account review agent is reading the book on ${CFG.mode === "live" ? "live ZoomInfo data" : "the stand-in data"}, then the prospecting agent searches and verifies people, and the exchange responder reads buyer requests. Every action goes through your policies. About a minute.`
      : "Each agent proposes actions. The hub checks every one against Meridian's policies before it runs, and logs the result."}</p></div>
    ${preparing ? "" : `<button class="zi-btn" onclick="runAgents()">Run agents</button>`}
  </div>`;
}

// Overview -------------------------------------------------------------------------------------
function hubOverview() {
  const props = HUB.proposals;
  const count = (v) => props.filter((p) => p.verdict === v).length;
  const credits = HUB.agents.reduce((n, a) => n + a.credits, 0);
  const t = HUB.truth.summary;
  const held = props.filter((p) => p.verdict === "held");
  const sendable = props.filter((p) => p.kind === "email" && p.verdict === "allowed" && !p.outcome).length;
  const live = CFG.mode === "live";
  return `
    <div class="hero"><h2>Good morning, Morgan</h2>
      <p>${esc(weekday())} · Meridian Supply runs ${HUB.agents.length} GTM agents on ZoomInfo · ${live ? "live ZoomInfo data" : "sample data"}</p></div>
    ${hubGuide()}
    ${notRunCard()}
    <div class="tiles">
      <div class="tile"><span class="l">Actions proposed today</span><span class="v">${props.length}</span><span class="s">${count("allowed")} allowed · ${count("held")} held · ${count("blocked")} blocked</span></div>
      <div class="tile zi"><span class="l">ZoomInfo credits spent</span><span class="v">${credits}</span><span class="s">across all agents, within each budget</span></div>
      <div class="tile"><span class="l">Records sent back</span><span class="v">${t.submitted}</span><span class="s">${t.fixes} fixes, ${t.confirmations} confirmations</span></div>
      <div class="tile"><span class="l">Decisions</span><span class="v">${HUB.decisions.length}</span><span class="s">${HUB.billing.decision_calls_replaced} ZoomInfo calls replaced</span></div>
    </div>
    <div class="grid-2" style="margin-top:16px">
      <div class="stack">
        <div class="card"><h4>Your agents ${betTag("agents")}</h4>
          <table class="t"><tr><th>Agent</th><th>Owner</th><th class="num">Credits</th><th class="num">Allowed</th><th class="num">Held</th><th class="num">Blocked</th></tr>
          ${HUB.agents.map((a) => `<tr><td><b>${esc(a.name)}</b><div class="faint small">${esc(a.platform)}</div></td><td>${esc(a.owner)}</td>
            <td class="num">${a.credits} / ${a.daily_credit_budget}</td><td class="num">${a.allowed}</td><td class="num">${a.held}</td><td class="num">${a.blocked}</td></tr>`).join("")}
          </table>
          <div class="row-btns"><button class="linkbtn" onclick="go('#/hub/agents')">Agents and policies</button>
            ${sendable ? `<button class="primary" onclick="sendAllowed()" ${HUB_BUSY ? "disabled" : ""}>Send ${plural(sendable, "allowed email")} (simulated)</button>` : ""}</div>
        </div>
        <div class="card"><h4>Held for a person or another agent</h4>
          ${held.length ? held.slice(0, 7).map((p) => `<div class="audit-line">${verdict(p.verdict)} <b>${esc(agentName(p.agent_id))}</b>: ${esc(p.summary)} <span class="faint">at ${esc(p.company)}</span>
            <div class="muted small">${esc(POLICY_NAME(p.policy_id))}: ${esc(p.reason)}</div></div>`).join("")
            : `<div class="muted">${HUB.ran ? "Nothing held." : "Run the agents to see what the policies hold."}</div>`}
        </div>
      </div>
      <div class="stack">
        <div class="card"><h4>What ZoomInfo does for these agents</h4>
          ${[
            ["decisions", "Decisions", "One call returns whether to act on an account, who's in the buying committee and why, with the ZoomInfo records behind it.", liveTag()],
            ["agents", "Control plane", "Every agent has an identity, a budget and scopes. Consent, do-not-contact and collision rules are checked on every action.", `<span class="chip plain">Enforced in code</span>`],
            ["truth", "Truth network", "Bounces, replies and conflicts your agents see go back to the record, and you earn credits for fixes.", simTag("Partly simulated")],
            ["exchange", "Buyer exchange", "Buyers' agents post needs anonymously. Your responder answers inside the exchange.", simTag()],
          ].map(([k, h, p, tag]) => `<div class="start"><div><div class="what">${h} ${tag}</div><div class="why">${p}</div></div>
            <button onclick="go('#/hub/${k}')">Open</button></div>`).join("")}
        </div>
        <div class="card"><h4>Mirage, the account review agent</h4>
          <p class="muted">Jordan's agent, built in-house on ZoomInfo's REST API. It runs the Monday review on ${live ? "live ZoomInfo data" : "sample data"} and is one of the three agents above.</p>
          <button onclick="go('#/home')">Open Jordan's workspace</button>
        </div>
      </div>
    </div>`;
}

function hubGuide() {
  const shared = CFG.shared_demo && CFG.shared_demo.shared;
  if (!shared || sessionStorage.getItem("mirage.hubguide") === "hidden") return "";
  return `<div class="card guide"><div class="guide-head"><h4>New here? Try it in four steps</h4>
      <button class="linkbtn" onclick="sessionStorage.setItem('mirage.hubguide','hidden'); renderHub()">Hide</button></div>
    <p class="muted">You're Morgan, who runs revenue operations at Meridian Supply (a made-up company). This is a prototype of what ZoomInfo could sell to every company that runs GTM agents.</p>
    <div class="guide-steps">
      <div class="gstep"><span class="num">1</span><div><div class="what">Decisions</div><div class="why">Ask about any company. One call, built from live ZoomInfo data.</div><button class="zi-btn" onclick="go('#/hub/decisions')">Decide</button></div></div>
      <div class="gstep"><span class="num">2</span><div><div class="what">Agents and policies</div><div class="why">See which actions were allowed, held or blocked, and turn a policy off.</div><button onclick="go('#/hub/agents')">Policies</button></div></div>
      <div class="gstep"><span class="num">3</span><div><div class="what">Truth network</div><div class="why">What the agents learned, sent back to ZoomInfo.</div><button onclick="go('#/hub/truth')">Truth network</button></div></div>
    </div></div>`;
}

// Agents and policies ----------------------------------------------------------------------------
function hubAgents() {
  const rows = HUB.proposals.filter((p) => (!HUB_FILTER.agent || p.agent_id === HUB_FILTER.agent)
    && (!HUB_FILTER.verdict || p.verdict === HUB_FILTER.verdict));
  const sendable = HUB.proposals.filter((p) => p.kind === "email" && p.verdict === "allowed" && !p.outcome).length;
  const col = HUB.policies.find((p) => p.policy_id === "collision") || {};
  return `
    <div class="bet-line">${betTag("agents")}<span class="muted-light">Every action an agent proposes is checked here before it reaches ZoomInfo or a customer. The checks are code, with tests.</span></div>
    ${notRunCard()}
    <div class="grid-3">
      ${HUB.agents.map((a) => `<div class="card agent-card"><div class="agent-head"><span class="agent-dot ${esc(a.agent_id)}"></span><h4>${esc(a.name)}</h4></div>
        <div class="kv">
          <span class="k">Owner</span><span>${esc(a.owner)}</span>
          <span class="k">Runs on</span><span>${esc(a.platform)}</span>
          <span class="k">Purpose</span><span>${esc(a.purpose)}</span>
          <span class="k">Scopes</span><span>${a.scopes.map((s) => `<span class="chip plain">${esc(s)}</span>`).join(" ")}</span>
          <span class="k">Credits today</span><span>${a.credits} of ${a.daily_credit_budget}
            <span class="gauge"><span class="fill" style="width:${a.daily_credit_budget ? Math.min(100, 100 * a.credits / a.daily_credit_budget) : 0}%"></span></span></span>
          <span class="k">Actions</span><span>${a.allowed} allowed · ${a.held} held · ${a.blocked} blocked</span>
        </div></div>`).join("")}
    </div>
    <div class="card" style="margin-top:16px"><h4>Meridian's policies <span class="faint small">checked in this order; the first one that stops an action decides</span></h4>
      ${HUB.policies.map((p) => `<div class="policy ${p.enabled ? "" : "off"}">
        <div><div class="what">${esc(p.name)} ${p.locked ? `<span class="faint small">always on</span>` : ""}</div><div class="why">${esc(p.rule)}
          ${p.policy_id === "collision" ? ` Window: <input type="number" min="0" max="90" value="${col.window_days}" style="width:64px" onchange="setWindow(this.value)"> days` : ""}</div></div>
        ${p.locked ? `<span class="chip plain">On</span>` : `<button class="${p.enabled ? "primary" : ""}" onclick="setPolicy('${p.policy_id}', ${!p.enabled})" ${HUB_BUSY ? "disabled" : ""}>${p.enabled ? "On" : "Off"}</button>`}
      </div>`).join("")}
    </div>
    <div class="card" style="margin-top:16px"><div class="audit-head"><h4>Audit log</h4>
      <div class="filters">
        <select onchange="filterAudit('agent', this.value)"><option value="">All agents</option>${HUB.agents.map((a) => `<option value="${a.agent_id}" ${HUB_FILTER.agent === a.agent_id ? "selected" : ""}>${esc(a.name)}</option>`).join("")}</select>
        <select onchange="filterAudit('verdict', this.value)"><option value="">All verdicts</option>${["allowed", "held", "blocked"].map((v) => `<option ${HUB_FILTER.verdict === v ? "selected" : ""}>${v}</option>`).join("")}</select>
        ${sendable ? `<button class="primary" onclick="sendAllowed()" ${HUB_BUSY ? "disabled" : ""}>Send ${plural(sendable, "allowed email")} (simulated)</button>` : ""}
      </div></div>
      <table class="t"><tr><th>Agent</th><th>Action</th><th>At</th><th>Verdict</th><th>Why</th><th>Outcome</th></tr>
      ${rows.map((p) => `<tr><td>${esc(agentName(p.agent_id))}</td><td>${esc(p.summary)}</td><td>${esc(p.company)}</td>
        <td>${verdict(p.verdict)}</td><td><span class="small">${p.policy_id ? `<b>${esc(POLICY_NAME(p.policy_id))}.</b> ` : ""}${esc(p.reason)}</span></td>
        <td class="small">${esc(p.outcome ? p.outcome.toLowerCase().replace("_", " ") : "")}</td></tr>`).join("") || `<tr><td colspan="6" class="muted">No actions yet.</td></tr>`}
      </table>
    </div>`;
}

// Decisions ------------------------------------------------------------------------------------
function hubDecisions() {
  const d = HUB.decisions[0];
  const book = WS ? WS.book.map((a) => [a.name, a.domain || ""]) : [];
  const picks = [...book.slice(0, 4), ...(CFG.mode === "live"
    ? [["Reckitt", "reckitt.com"], ["Henkel", "henkel.com"]] : [["Summit Apparel", ""], ["Northgate 3PL", ""]])];
  const busy = HUB_BUSY === "decide";
  return `
    <div class="bet-line">${betTag("decisions")}<span class="muted-light">Today an agent calls search, Scoops and contacts, then scores the rows itself. Here it makes one call and gets an answer it can act on.</span></div>
    <div class="card"><form class="decide-form" onsubmit="submitDecide(event)">
      <input id="dec-name" type="text" placeholder="Company name" value="${esc(DECIDE_FORM.name)}">
      <input id="dec-domain" type="text" placeholder="Domain (optional)" value="${esc(DECIDE_FORM.domain)}">
      <button class="zi-btn" type="submit" ${busy ? "disabled" : ""}>${busy ? "Deciding…" : "Decide"}</button>
      <span class="faint small">Free calls only. Verifying people is a separate, approved step.</span>
    </form>
    <div class="acct-picks">${picks.map(([n, dom]) => `<button class="acct-pick" onclick="decideCompany('${esc(n).replace(/'/g, "\\'")}', '${esc(dom)}')" ${busy ? "disabled" : ""}>${esc(n)}</button>`).join("")}</div>
    </div>
    ${busy ? `<div class="card"><span class="spinner"></span> Calling ZoomInfo: company match, Scoops, new leaders, recommended contacts, committee search…</div>` : ""}
    ${d ? decisionView(d) : `<div class="card muted">Pick a company above. The answer comes back as one object, with every reason tied to a ZoomInfo record.</div>`}
    ${HUB.decisions.length > 1 ? `<div class="card"><h4>Earlier decisions</h4>${HUB.decisions.slice(1).map((x) => `<div class="audit-line"><b>${esc(x.decision.company ? x.decision.company.name : x.asked.name)}</b> ${verdictBadge(x.decision.verdict)} <span class="faint small">${esc(x.decision.confidence || "")} confidence · replaced ${x.under_the_hood.calls} calls</span></div>`).join("")}</div>` : ""}
    <details class="card"><summary><b>The tool an agent would call</b> <span class="faint small">on ZoomInfo's MCP server and API</span></summary><pre class="mono json">${esc(JSON.stringify(HUB.tool_spec, null, 2))}</pre></details>`;
}

const verdictBadge = (v) => `<span class="dv ${esc((v || "").toLowerCase().replace(/[^a-z]+/g, "-"))}">${esc(v)}</span>`;

function decisionView(x) {
  const d = x.decision, u = x.under_the_hood;
  const kb = (b) => b >= 1024 ? `${(b / 1024).toFixed(1)} KB` : `${b} bytes`;
  return `<div class="grid-2 dec-grid">
    <div class="stack">
      <div class="card"><div class="dec-head">
        <div><div class="faint small">Decision ${esc(d.decision_id)} · as of ${esc(d.as_of)}</div>
          <h3>${esc(d.company ? d.company.name : x.asked.name)} ${d.company ? `<span class="faint small">${esc(d.company.domain)} · ${esc(d.company.where || "")}</span>` : ""}</h3>
          ${d.named_account ? `<span class="chip plain">Named account · owned by Jordan's agent</span>` : ""}</div>
        <div class="dec-verdict">${verdictBadge(d.verdict)}${d.confidence ? `<div class="faint small">${esc(d.confidence)} confidence · score ${d.score}</div>` : ""}</div>
      </div>
      <div class="next"><b>Next action.</b> ${esc(d.next_action)}</div>
      ${d.candidates ? `<div class="cands">${d.candidates.map((c) => `<button onclick="decideCompany('${esc(x.asked.name).replace(/'/g, "\\'")}', '', '${esc(c.company_id)}')">${esc(c.name)} · ${esc(c.where || "")}${c.employees ? ` · ${Number(c.employees).toLocaleString()} employees` : ""}</button>`).join("")}</div>` : ""}
      </div>
      ${d.why_now.length ? `<div class="card"><h4>Why now ${liveTag()}</h4>${d.why_now.map((w) => `<div class="ev2"><div>${esc(w.summary)}</div>
        <div class="when">${esc(w.date || "no date")} · ${esc(w.source)} · record ${esc(w.record_id)} · ${w.points} points</div></div>`).join("")}</div>` : ""}
      ${d.committee.length ? `<div class="card"><h4>Buying committee ${liveTag()}</h4><table class="t"><tr><th>Seat</th><th>Person</th><th>State</th><th>Why this person</th></tr>
        ${d.committee.map((c) => `<tr><td>${esc(c.seat)}</td><td>${c.person ? `<b>${esc(c.person)}</b><div class="faint small">${esc(c.title)}</div>` : `<span class="faint">${esc(c.note)}</span>`}</td>
          <td>${c.state ? state(c.state === "Budget-Held" ? "Unverified candidate" : c.state) : ""}</td><td class="small">${esc(c.why || "")}</td></tr>`).join("")}</table></div>` : ""}
      ${d.limits && d.limits.length ? `<div class="card"><h4>Limits the decision states</h4><ul class="list">${d.limits.map((l) => `<li class="muted">${esc(l)}</li>`).join("")}</ul></div>` : ""}
    </div>
    <div class="stack">
      <div class="card compare"><h4>What this one call replaced</h4>
        <div class="cmp"><div class="cmp-col"><div class="l">Agent on today's tools</div><div class="v">${u.calls} calls</div>
          <div class="s">${u.rows} rows, ${kb(u.bytes)} back${u.tokens_est ? ` (about ${u.tokens_est.toLocaleString()} tokens)` : ""}; the agent ranks and places people itself</div></div>
        <div class="cmp-col zi"><div class="l">With a decision call</div><div class="v">1 call</div>
          <div class="s">${kb(u.decision_bytes)} (about ${u.decision_tokens_est.toLocaleString()} tokens), ranked and cited</div></div></div>
        <details><summary class="small">The ${u.calls} calls it made for you</summary>
          <table class="t">${u.call_log.map((c) => `<tr><td class="tool mono">${esc(c.tool)}</td><td class="small">${esc(c.request)}</td><td class="num">${c.rows}</td><td class="small">${esc(c.status)}</td></tr>`).join("")}</table></details>
      </div>
      <details class="card"><summary><b>The response your agent gets</b></summary><pre class="mono json">${esc(JSON.stringify(d, null, 2))}</pre></details>
    </div>
  </div>`;
}

// Truth network --------------------------------------------------------------------------------
function hubTruth() {
  const t = HUB.truth, s = t.summary;
  const sendable = HUB.proposals.filter((p) => p.kind === "email" && p.verdict === "allowed" && !p.outcome).length;
  return `
    <div class="bet-line">${betTag("truth")}<span class="muted-light">Agents see the truth on every send: bounces, replies, people who moved. Each observation goes back to the ZoomInfo record it is about.</span></div>
    ${notRunCard()}
    <div class="flow">
      ${["An agent sees an outcome", "A correction with the record ID", "Other customers' agents agree", "ZoomInfo updates the record", "Credits back to the customer"]
        .map((x, i) => `<div class="flow-step ${i >= 2 ? "sim" : ""}"><span class="num">${i + 1}</span>${esc(x)}</div>`).join("")}
    </div>
    <p class="faint small">Steps 1 and 2 are real in this prototype. Steps 3 to 5 need ZoomInfo's side, so they are simulated and marked.</p>
    <div class="tiles">
      <div class="tile"><span class="l">Sent back</span><span class="v">${s.submitted}</span><span class="s">from Meridian's agents today</span></div>
      <div class="tile"><span class="l">Fixes</span><span class="v">${s.fixes}</span><span class="s">bounced, wrong person, conflicting record</span></div>
      <div class="tile"><span class="l">Confirmations</span><span class="v">${s.confirmations}</span><span class="s">delivered or replied: record marked fresh</span></div>
      <div class="tile zi"><span class="l">Credits back ${simTag()}</span><span class="v">${s.credits_back}</span><span class="s">${s.updated} records updated after a second source</span></div>
    </div>
    ${sendable ? `<div class="card run-card"><div><h4>${plural(sendable, "allowed email")} not sent yet</h4><p class="muted">Sending is simulated. Each outcome becomes a correction or a confirmation here.</p></div>
      <button class="primary" onclick="sendAllowed()" ${HUB_BUSY ? "disabled" : ""}>Send (simulated)</button></div>` : ""}
    <div class="card" style="margin-top:16px"><h4>Corrections and confirmations</h4>
      <table class="t"><tr><th>Record</th><th>What the agent saw</th><th>Agent</th><th class="num">Other customers ${simTag()}</th><th>Status ${simTag()}</th><th class="num">Credits</th></tr>
      ${t.rows.map((r) => `<tr><td class="mono">${esc(r.record_type)} ${esc(r.record_id)}<div class="faint small">field: ${esc(r.field)}</div></td>
        <td><b>${esc(r.label)}</b><div class="muted small">${esc(r.evidence)}</div></td><td>${esc(agentName(r.agent))}</td>
        <td class="num">${r.outcome === "CONFIRMED" ? "–" : r.corroborated_by}</td><td>${esc(r.status)}</td><td class="num">${r.credits_back || ""}</td></tr>`).join("")
        || `<tr><td colspan="6" class="muted">Nothing yet. Run the agents, then send the allowed emails.</td></tr>`}
      </table>
      ${t.rows.length ? `<details><summary class="small">The payload ZoomInfo receives</summary><pre class="mono json">${esc(JSON.stringify(t.rows[0].payload, null, 2))}</pre></details>` : ""}
    </div>`;
}

// Buyer exchange -------------------------------------------------------------------------------
function hubExchange() {
  return `
    <div class="bet-line">${betTag("exchange")}<span class="muted-light">Buyers' agents post what they need. Buyers stay anonymous until they accept a seller. Everything on this screen is made up.</span></div>
    ${notRunCard()}
    <div class="stack">
    ${HUB.exchange.map((r) => {
      const m = r.match || { fit: "Not checked", score: 0, matched_on: [] };
      return `<div class="card xreq ${m.fit === "Not a fit" ? "dim" : ""}">
        <div class="dec-head"><div><div class="faint small">Request ${esc(r.request_id)} · posted ${esc(r.posted)} · answer by ${esc(r.respond_by)} ${simTag("Made-up buyer")}</div>
          <h3>${esc(r.revealed ? r.revealed.company : r.buyer)}</h3>${r.revealed ? `<div class="muted">${esc(r.buyer)} · contact: ${esc(r.revealed.contact)}</div>` : ""}</div>
          <div class="dec-verdict"><span class="dv ${m.fit === "Strong fit" ? "act-now" : m.fit === "Not a fit" ? "not-now" : "watch"}">${esc(m.fit)}</span>
            <div class="faint small">${m.matched_on.length ? `matched on ${esc(m.matched_on.join(", "))}` : ""}</div></div></div>
        <p><b>Need.</b> ${esc(r.need)} <span class="faint">Budget ${esc(r.budget)}.</span></p>
        ${r.response ? `<div class="draft-box"><div class="faint small">Exchange responder · answered inside the exchange</div>${esc(r.response)}</div>` : ""}
        <div class="row-btns"><span class="faint small">Status: ${esc(r.status)}</span>
          ${r.response && !r.revealed ? `<button onclick="acceptRequest('${r.request_id}')" ${HUB_BUSY ? "disabled" : ""}>Simulate the buyer accepting</button>` : ""}</div>
      </div>`;
    }).join("")}
    </div>`;
}

// Usage and billing ----------------------------------------------------------------------------
function hubBilling() {
  const b = HUB.billing;
  const per = (v) => v === null || v === undefined ? "–" : v;
  return `
    <div class="bet-line">${betTag("billing")}<span class="muted-light">Today a customer pays for every record, including ones that turn out wrong. Here the same day is priced on outcomes.</span></div>
    ${notRunCard()}
    <div class="card"><h4>Spend by agent ${liveTag(CFG.mode === "live" ? "Live credit counts" : "Stand-in credit counts")}</h4>
      <table class="t"><tr><th>Agent</th><th class="num">ZoomInfo calls</th><th class="num">Credits</th><th class="num">Daily budget</th><th class="num">Emails sent</th><th class="num">Records sent back</th></tr>
      ${HUB.agents.map((a) => `<tr><td>${esc(a.name)}</td><td class="num">${a.calls}</td><td class="num">${a.credits}</td><td class="num">${a.daily_credit_budget}</td><td class="num">${a.sent}</td><td class="num">${a.corrections}</td></tr>`).join("")}
      <tr><td>Decisions</td><td class="num">${b.decision_calls_replaced}</td><td class="num">0</td><td class="num">–</td><td class="num">–</td><td class="num">–</td></tr>
      </table></div>
    <div class="grid-2" style="margin-top:16px">
      <div class="card"><h4>Today: pay per record</h4>
        <div class="big">${b.today.credits} credits</div>
        <div class="kv"><span class="k">Per accepted action</span><span>${per(b.today.per_accepted)}</span>
          <span class="k">Records that proved wrong</span><span>${b.outcome.refunds}, charged in full</span></div></div>
      <div class="card zi-card"><h4>Pay for outcomes ${simTag("Illustrative prices")}</h4>
        <div class="big">${b.outcome.credits} credits</div>
        <div class="kv"><span class="k">Per accepted action</span><span>${per(b.outcome.per_accepted)}</span>
          <span class="k">Refunded</span><span>${plural(b.outcome.refunds, "record")} that bounced or conflicted</span>
          <span class="k">Credits back</span><span>${b.outcome.credits_back} for fixes confirmed by another customer</span>
          <span class="k">Decisions</span><span>${b.outcome.decisions} at ${b.outcome.price_per_decision} credit each</span></div></div>
    </div>
    <p class="faint small">Accepted actions are emails that were delivered or answered (${b.accepted_actions} so far). The outcome prices are an example to show the shape of the model, not a proposal for specific numbers.</p>`;
}
