// Mirage: renders a run from the JSON API. No framework, no build step.
const $ = (s) => document.querySelector(s);
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const plural = (n, one, many) => `${n} ${n === 1 ? one : many || one + "s"}`;
let RUN = null, CFG = null, LAST_SENT = null;
const SENT_LOG = [];  // everything sent this session (simulated), for the Outreach screen
const OPEN = new Set();
let SHOW_DETAILS = false, ASKING = false;

const STATE = { "Verified": "ok", "Budget-Held": "warn", "Stale/Conflict": "bad", "Ambiguous": "warn", "Unverified candidate": "" };
const state = (s) => `<span class="state ${STATE[s] ?? ""}">${esc(s)}</span>`;
const gapChip = (g) => `<span class="chip gap">${esc(g.item)} ${esc(g.text)}</span>`;

// Any POST to the review or Find audiences reaches ZoomInfo: the header's red dot pulses while it's in flight.
let ZI_INFLIGHT = 0;
async function api(path, body) {
  const zi = body !== undefined && /^\/api\/(runs|find|hub\/(run|decide))/.test(path);
  if (zi) { ZI_INFLIGHT++; document.body.classList.add("zi-calling"); setZiText(); }
  try {
    const res = await fetch(path, body === undefined ? {} : {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || res.statusText);
    return data;
  } finally {
    if (zi) { ZI_INFLIGHT--; if (!ZI_INFLIGHT) document.body.classList.remove("zi-calling"); setZiText(); }
  }
}

function setZiText() {
  const el = document.querySelector("#zi-status .txt");
  if (el) el.textContent = ZI_INFLIGHT ? "Calling ZoomInfo…" : "ZoomInfo";
}

const runChanged = () => { if (window.onRunChanged) window.onRunChanged(); };

async function init() {
  CFG = await api("/api/config");
  $("#budget").value = CFG.budget;
  const badge = $("#data-badge");
  if (CFG.mode === "live") { badge.textContent = "Live ZoomInfo data"; badge.className = "pill live"; badge.title = "Every ZoomInfo figure on screen comes from a live call."; }
  else {
    badge.textContent = "Sample data · ZoomInfo stand-in";
    badge.className = "pill sample";
    badge.title = "Real company names, made-up people and signals. Not ZoomInfo data.";
  }
  $("#assistant-mode").textContent = CFG.assistant === "claude" ? "AI + ZoomInfo tools" : "Scripted · no AI key";
  const sd = CFG.shared_demo || {};
  if (sd.shared) {
    const note = $("#shared-note");
    note.textContent = sd.below_floor
      ? "Shared demo link. The ZoomInfo credits set aside for this link are used up, so it now runs on the built-in stand-in data."
      : `Shared demo link on live ZoomInfo data. Everyone sees the same review, refreshed once a day. Today: ${sd.paid_left} paid credits and ${sd.questions_left} assistant questions left.`;
    note.classList.remove("hidden");
  }
  renderMetrics();
}

$("#layer-btn").addEventListener("click", () => {
  const off = document.body.classList.toggle("layer-off");
  $("#layer-btn").textContent = off ? "ZoomInfo layer: off" : "ZoomInfo layer: on";
  $("#layer-btn").classList.toggle("on", !off);
});

$("#run-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const btn = $("#run-btn");
  btn.disabled = true; btn.textContent = "Running…";
  // A live run makes about 45 ZoomInfo calls and a few Claude calls in one request, so show that it's working.
  const t0 = Date.now();
  const where = CFG && CFG.mode === "live" ? "live ZoomInfo" : "sample data";
  const prog = document.createElement("div");
  prog.id = "progress"; prog.className = "progress-card";
  const tick = () => { prog.innerHTML = `<div class="empty-title">Running the review against ${where}…</div>
    <div class="empty-body">Plan, resolve accounts, read Scoops and new leaders, build buying committees, verify people, then AI writes the drafts.
    A live run takes 1–2 minutes. <b>${Math.round((Date.now() - t0) / 1000)}s</b></div>`; };
  tick();
  const timer = setInterval(tick, 1000);
  $("#empty").style.display = "none";
  $("#accounts").before(prog);
  try {
    RUN = await api("/api/runs", { budget: Number($("#budget").value) });
    OPEN.clear(); LAST_SENT = null;
    const first = RUN.accounts.find((a) => a.rank === 1);
    if (first) OPEN.add(first.account.account_id);
    render(); runChanged();
  } catch (err) { alert(err.message); }
  clearInterval(timer); prog.remove();
  if (!RUN) $("#empty").style.display = "";
  btn.disabled = false; btn.textContent = "Run review";
});

async function act(path, body = {}) {
  try {
    const out = await api(`/api/runs/${RUN.run_id}/${path}`, body);
    if (out.last_sent) { LAST_SENT = out.last_sent; SENT_LOG.push(...out.last_sent); }
    RUN = out; render(); runChanged();
  } catch (err) { alert(err.message); }
}

function toggle(id) { OPEN.has(id) ? OPEN.delete(id) : OPEN.add(id); renderAccounts(); }
function toggleDetails() { SHOW_DETAILS = !SHOW_DETAILS; renderSendbar(); renderDetails(); }

function render() {
  $("#empty").classList.add("hidden");
  renderMetrics(); renderAccounts(); renderOthers(); renderSendbar(); renderDetails(); renderChat();
}

// Metrics ------------------------------------------------------------------------
function renderMetrics() {
  const m = (l, v, s) => `<div class="metric${l === "Credits used" ? " zi" : ""}"><div class="l">${l}</div><div class="v">${v}</div><div class="s">${s || "&nbsp;"}</div></div>`;
  if (!RUN) {
    $("#metrics").innerHTML = m("Worth a move this week", "–") + m("Drafts ready", "–") + m("Held for your review", "–") + m("Credits used", "–", `budget ${CFG ? CFG.budget : ""}`);
    return;
  }
  const acts = RUN.accounts.flatMap((a) => a.actions);
  const drafts = acts.filter((x) => x.kind === "outreach" && x.draft && !x.blocked_reason);
  const open = drafts.filter((x) => !x.decision).length;
  const approved = drafts.filter((x) => x.decision === "approved").length;
  const held = acts.filter((x) => x.blocked_reason && x.kind !== "find_person").length;
  const s = RUN.receipt.summary;
  $("#metrics").innerHTML =
    m("Worth a move this week", `${RUN.metrics.ranked} of ${RUN.metrics.accounts_in_book}`, "accounts in your book") +
    m("Drafts ready", open, approved ? `${approved} approved` : "verified people only") +
    m("Held for your review", held, "needs a decision or credits") +
    m("Credits used", `${s.charged} / ${s.budget}`, ziBalanceLine() || `${s.paid_calls} paid calls · ${s.calls - s.paid_calls} free`);
}

// Accounts -----------------------------------------------------------------------
function focusAccounts() {
  const ranked = RUN.accounts.filter((a) => a.rank).sort((x, y) => x.rank - y.rank);
  const flagged = RUN.accounts.filter((a) => !a.rank && (a.resolution === "Ambiguous" || a.scope_note));
  return [...ranked, ...flagged];
}

function nextStep(a) {
  if (a.resolution === "Ambiguous") return "Choose company";
  const drafts = a.actions.filter((x) => x.kind === "outreach" && x.draft && !x.blocked_reason && !x.decision).length;
  const credits = a.actions.filter((x) => x.kind === "approve_credits").reduce((n, x) => n + x.credits_needed, 0);
  if (drafts) return `Review ${plural(drafts, "draft")}`;
  if (credits) return `Approve ${plural(credits, "credit")}`;
  if (!a.rank) return "Details";
  return "Open";
}

function renderAccounts() {
  if (!RUN) return;
  const list = focusAccounts();
  $("#accounts").innerHTML = `<div class="list-card">
    <div class="list-title">Target accounts this week</div>
    ${list.map(renderRow).join("") || `<div class="row"><div class="row-head">No account has a strong enough reason this week.</div></div>`}
  </div>`;
}

function renderRow(a) {
  const id = a.account.account_id, open = OPEN.has(id);
  const flags = a.single_threaded ? `<span class="chip flag">Single-threaded</span>` : "";
  const zi = a.zoominfo_used.length ? `<span class="chip zi layer-only">ZoomInfo: ${esc(a.zoominfo_used.join(", "))}</span>` : "";
  const gaps = a.gaps.slice(0, 2).map((g) => `<span class="layer-only">${gapChip(g)}</span>`).join("");
  return `<div class="row">
    <div class="row-head" onclick="toggle('${id}')">
      <span class="rank ${a.rank ? "top" : ""}">${a.rank || "·"}</span>
      <div>
        <div class="name">${esc(a.account.name)}</div>
        <div class="headline">${esc(a.headline)}</div>
        <div class="chips">${flags}${zi}${gaps}</div>
      </div>
      <span class="row-btns"><button onclick="event.stopPropagation(); location.hash='#/account/${id}'">Full account</button>
      <button class="${open ? "" : "primary"}" onclick="event.stopPropagation(); toggle('${id}')">${open ? "Close" : esc(nextStep(a))}</button></span>
    </div>
    ${open ? renderDetail(a) : ""}
  </div>`;
}

function renderDetail(a) {
  const words = ((typeof WS !== "undefined" && WS && WS.seller && WS.seller.relevance_keywords) || []).map((k) => k.toLowerCase());
  const fit = (s) => words.filter((k) => (s.summary || "").toLowerCase().includes(k)).length;
  const sigs = a.signals.slice().sort((x, y) => (y.weight - x.weight) || (fit(y) - fit(x)));
  const ev = sigs.map((s) => `<div class="ev ${s.state === "Verified" ? "" : "weak"}">
      <span>${esc(s.summary)}</span><span class="when">${esc(s.date || "no date")}</span>
      <span class="chip zi layer-only">${esc(s.source_tool)}</span></div>`).join("");
  let body = "";
  if (a.resolution === "Ambiguous") {
    body += `<h4>Which company do you mean?</h4>
      <div class="muted">ZoomInfo returns ${a.candidates.length} records with the same name. Nothing is enriched until you pick.</div>
      <div class="cands">${a.candidates.map((c) => `<button onclick="act('pick-company',{account_id:'${a.account.account_id}',company_id:'${esc(c.company_id)}'})">
        <b>${esc(c.name)}</b> · ${esc(c.domain || "no website")}<br><span class="muted">${esc([c.city, c.country].filter(Boolean).join(", "))}${c.employees ? " · " + Number(c.employees).toLocaleString() + " employees" : ""}${c.parent_name ? " · part of " + esc(c.parent_name) : ""}</span></button>`).join("")}</div>`;
  } else {
    body += `<h4>Why now</h4>`;
    if (a.why_now_text && a.why_now_writer === "claude") body += `<p class="whynow">${esc(a.why_now_text)}</p>`;
    if (a.scope_note) body += `<p class="whynow muted">${esc(a.scope_note)}</p>`;
    body += ev || `<div class="muted">No signals in the last 90 days.</div>`;
  }
  if (a.seats.length) {
    body += `<h4>Buying committee</h4><div class="seats">${a.seats.map(renderSeat).join("")}</div>`;
  }
  const acts = a.actions.filter((x) => x.kind !== "pick_company");
  if (acts.length) body += `<h4>Next steps</h4>${acts.map(renderAction).join("")}`;
  if (a.gaps.length) body += `<div class="layer-only"><h4>Where ZoomInfo fell short</h4>${a.gaps.map(gapChip).join("")}</div>`;
  return `<div class="detail">${body}</div>`;
}

function renderSeat(s) {
  const p = s.person;
  if (!p) return `<div class="seat empty"><div class="lab">${esc(s.label)}</div><div class="who">Nobody found</div><div class="t">Ask your champion who owns this</div></div>`;
  const contact = p.state === "Verified" && p.contactable === false ? `<div class="t">Opted out of contact</div>` : "";
  return `<div class="seat" title="${esc(p.state_reason)}${s.fit_reason ? " · Fit: " + esc(s.fit_reason) : ""}">
    <div class="lab">${esc(s.label)}${s.covered_by_crm ? " · in your CRM" : ""}</div>
    <div class="who">${esc(p.first_name)} ${esc(RUN.mode === "live" && p.last_name ? p.last_name[0] + "." : p.last_name)}</div>
    <div class="t">${esc(p.title)}</div>
    ${state(p.state)}${contact}
  </div>`;
}

// The evidence a draft cites, so the AE can check each claim before approving.
function renderCites(ids) {
  const byId = {};
  RUN.accounts.forEach((a) => (a.signals || []).forEach((s) => { byId[s.signal_id] = s; }));
  const items = (ids || []).map((id) => byId[id]).filter(Boolean);
  if (!items.length) return "";
  return `<div class="cites"><div class="lab">Cites ${plural(items.length, "evidence item")} from ZoomInfo</div><ul>${items.map((s) =>
    `<li>${esc(s.summary)} <span class="muted">· ${esc(s.date || "no date")} · <span class="mono">${esc(s.source_tool)}</span></span></li>`).join("")}</ul></div>`;
}

function renderAction(x) {
  let right = "";
  if (x.kind === "outreach" && x.draft && !x.blocked_reason) {
    const sent = (RUN.sent_action_ids || []).includes(x.action_id);
    right = sent ? `<span class="done sent">Sent</span>` : x.decision
      ? `<span class="done ${x.decision === "approved" ? "" : "no"}">${x.decision === "approved" ? "Approved" : "Skipped"}</span>`
      : `<button class="primary" onclick="act('decide',{action_id:'${esc(x.action_id)}',decision:'approved'})">Approve</button>
         <button onclick="act('decide',{action_id:'${esc(x.action_id)}',decision:'rejected'})">Skip</button>`;
  } else if (x.kind === "approve_credits") {
    right = `<button class="primary" onclick="act('approve-credits',{person_id:'${esc(x.person_id)}'})">Approve ${plural(x.credits_needed, "credit")}</button>`;
  }
  const draft = x.draft ? `<details class="draft"><summary>${esc(x.draft.subject)} · written by ${esc(x.draft.writer === "claude" ? "AI" : x.draft.writer)}</summary>
      <pre>${esc(x.draft.body)}</pre>${renderCites(x.draft.cited_evidence_ids)}</details>` : "";
  return `<div class="action ${x.blocked_reason ? "blocked" : ""}">
    <div class="action-row"><span class="t">${esc(x.title)}</span><span class="d">${esc(x.detail)}</span>${right}</div>
    ${x.blocked_reason && x.kind !== "approve_credits" ? `<div class="reason">${esc(x.blocked_reason)}</div>` : ""}
    ${draft}
  </div>`;
}

function renderOthers() {
  const shown = new Set(focusAccounts().map((a) => a.account.account_id));
  const rest = RUN.accounts.filter((a) => !shown.has(a.account.account_id));
  if (!rest.length) { $("#others").innerHTML = ""; return; }
  $("#others").innerHTML = `<details class="others"><summary>${plural(rest.length, "other account")} with no strong reason this week</summary>
    <div class="list-card">${rest.map((a) => `<div class="mini"><span class="n">${esc(a.account.name)}</span>
      <span class="h">${esc(a.headline)}${a.zoominfo_used.length ? ` <span class="chip zi layer-only">ZoomInfo: ${esc(a.zoominfo_used.join(", "))}</span>` : ""}${a.gaps.map((g) => `<span class="layer-only">${gapChip(g)}</span>`).join("")}</span></div>`).join("")}</div>
  </details>`;
}

// Send and details -----------------------------------------------------------------
function renderSendbar() {
  const sent = new Set(RUN.sent_action_ids || []);
  const approved = RUN.accounts.flatMap((a) => a.actions).filter((x) => x.decision === "approved" && !sent.has(x.action_id)).length;
  let txt = approved ? `${plural(approved, "draft")} approved and ready to send.` : "Approve drafts above, then send them from here.";
  if (LAST_SENT && LAST_SENT.length) {
    const bad = LAST_SENT.filter((s) => s.outcome === "BOUNCED" || s.outcome === "WRONG_PERSON");
    txt = `Sent ${LAST_SENT.length} (simulated). ` + (bad.length
      ? bad.map((s) => `${s.person} ${s.outcome === "BOUNCED" ? "bounced" : "replied that they're the wrong person"}`).join("; ") + `. ${bad.length === 1 ? "That's" : "Those are"} now a correction record for ZoomInfo.`
      : "No bounces.");
  }
  $("#sendbar").innerHTML = `<div class="sendbar"><span class="txt">${esc(txt)}</span>
    <span><button class="linkbtn" onclick="toggleDetails()">${SHOW_DETAILS ? "Hide run details" : "Run details"}</button>
    <button class="primary" ${approved ? "" : "disabled"} onclick="act('close-loop')">Send ${approved || ""} approved</button></span></div>`;
}

// What ZoomInfo's own balance says, next to Mirage's cautious count (live mode only).
function ziBalanceLine() {
  const z = RUN.receipt.zoominfo_balance || {};
  if (z.charged === null || z.charged === undefined) return "";
  return `ZoomInfo balance ${Math.round(z.start)} → ${Math.round(z.now)}: ${z.charged} charged`;
}

function renderDetails() {
  if (!SHOW_DETAILS) { $("#details-wrap").innerHTML = ""; return; }
  const s = RUN.receipt.summary, m = RUN.metrics, p = RUN.plan;
  const pct = s.budget ? Math.min(100, (100 * s.charged) / s.budget) : 0;
  const calls = RUN.receipt.calls.map((c) => `<tr><td>${esc(c.step)}</td><td class="mono">${esc(c.tool)}</td><td>${esc(c.request)}</td>
      <td>${esc(c.status.replace(/_/g, " "))}</td><td class="num">${c.credits_estimated}</td><td class="num">${c.credits_charged}</td></tr>`).join("");
  const li = (xs, f) => xs.length ? `<ul class="list">${xs.map((x) => `<li>${f(x)}</li>`).join("")}</ul>` : `<div class="muted">None yet</div>`;
  $("#details-wrap").innerHTML = `<div class="details">
    <h4>Plan, before any paid call</h4>
    <div>${esc(p.context)} Paid estimate: up to ${p.paid_estimate_upper_bound} credits against a budget of ${p.budget}. ${p.fits_budget ? "Fits." : esc(p.if_over_budget)}</div>
    <h4>Credits</h4>
    <div class="gauge"><div class="fill" style="width:${pct}%"></div></div>
    <div class="muted">Mirage counted ${s.charged} of ${s.budget} (the larger of its estimate and the balance change, per call) · estimated ${s.estimated} · ${s.calls} calls, ${s.paid_calls} paid, ${s.skipped_for_budget} skipped for budget</div>
    ${ziBalanceLine() ? `<div><b>${esc(ziBalanceLine())}.</b> <span class="muted">A record already enriched today costs nothing again, so ZoomInfo can charge less than Mirage counts.</span></div>` : ""}
    <h4>Guardrails</h4>
    <div>Drafts for people who aren't verified: <b>${m.drafts_on_non_verified_people}</b> · Over budget: <b>${m.over_budget ? "yes" : "no"}</b> · Credits per outreach-ready action: <b>${m.credits_per_outreach_ready_action ?? "–"}</b></div>
    ${RUN.fallbacks.length ? `<h4>Fallbacks</h4>${li(RUN.fallbacks, esc)}` : ""}
    ${RUN.writer_notes.length ? `<h4>Writer notes</h4>${li(RUN.writer_notes, esc)}` : ""}
    <h4>Records for ZoomInfo (${RUN.corrections.length})</h4>
    ${li(RUN.corrections, (c) => `<b>${esc(c.outcome_code)}</b> <span class="mono">${esc(c.zoominfo_id)}</span> · ${esc(c.field)}: ${esc(c.evidence)}`)}
    ${RUN.feedback.length ? `<h4>Submit Feedback payloads</h4>${li(RUN.feedback, (f) => `${esc(f.status)}<br><span class="mono">${esc(f.message)}</span>`)}` : ""}
    <h4>CRM changes (simulated)</h4>
    ${li(RUN.crm_diff, (d) => `<span class="mono">${esc(JSON.stringify(d))}</span>`)}
    <h4>Every call (${s.calls})</h4>
    <table><tr><th>Step</th><th>Tool</th><th>Request</th><th>Status</th><th class="num">Est</th><th class="num">Paid</th></tr>${calls}</table>
    <h4>Timeline</h4>
    ${li(RUN.timeline, esc)}
  </div>`;
}

// Assistant ----------------------------------------------------------------------------
function renderChat() {
  const el = $("#chat");
  if (!RUN) return;
  const turns = RUN.chat || [];
  if (!turns.length && !ASKING) {
    el.innerHTML = `<div class="hint">Ask about any account. The assistant calls ZoomInfo and shows each call and its cost.</div>
      <div class="examples">${(RUN.examples || CFG.examples || []).map((q) => `<button onclick="ask(${esc(JSON.stringify(q))})">${esc(q)}</button>`).join("")}</div>`;
    return;
  }
  el.innerHTML = turns.map(renderTurn).join("") + (ASKING ? `<div class="q">${esc(ASKING)}</div><div class="hint">Working…</div>` : "");
  el.scrollTop = el.scrollHeight;
}

function renderTurn(t) {
  const trace = t.trace.length ? `<div class="trace">${t.trace.map((x) => `<div>${esc(x.source)} · ${esc(x.tool)} · ${esc(x.cost)}${x.tool === "get_account" ? "" : ` · <span class="rv">${esc(x.count)} ${x.tool === "enrich_contacts" ? "enriched" : "found"}</span>`}</div>`).join("")}</div>` : "";
  let pending = "";
  if (t.pending) {
    const pd = t.pending;
    pending = pd.status === "waiting"
      ? `<div class="approve-card">Verify ${plural(pd.people.length, "person", "people")} at ${esc(pd.account)} for up to ${plural(pd.credits, "credit")}?
          <div class="btns"><button class="primary" onclick="decideChat('${t.id}', true)">Approve ${plural(pd.credits, "credit")}</button>
          <button onclick="decideChat('${t.id}', false)">Not now</button></div></div>`
      : `<div class="hint">${pd.status === "approved" ? `You approved up to ${plural(pd.credits, "credit")}.` : "You declined the spend."}</div>`;
  }
  const people = t.people && t.people.length && (!t.pending || t.pending.status !== "waiting")
    ? `<div class="people">${t.people.map((p) => `<div class="person"><span class="who">${esc(p.name)} · ${esc(p.country)}</span>${state(p.state)}</div>`).join("")}</div>` : "";
  const gaps = t.gaps && t.gaps.length ? `<div class="layer-only">${t.gaps.map(gapChip).join("")}</div>` : "";
  return `<div class="q">${esc(t.question)}</div>${trace}
    <div class="a">${esc(t.answer)}${t.mode === "scripted" && CFG.assistant === "claude" ? "" : ""}${t.note ? `<div class="note">${esc(t.note)}</div>` : ""}</div>
    ${pending}${people}${gaps}`;
}

async function ask(q) {
  if (!RUN) { alert("Run the review first."); return; }
  q = (q || "").trim();
  if (!q || ASKING) return;
  ASKING = q; $("#ask-input").value = ""; renderChat();
  try { RUN = await api(`/api/runs/${RUN.run_id}/ask`, { question: q }); }
  catch (err) { alert(err.message); }
  ASKING = false; render(); runChanged();
}

async function decideChat(turnId, approve) {
  try { RUN = await api(`/api/runs/${RUN.run_id}/ask/decide`, { turn_id: turnId, approve }); render(); runChanged(); }
  catch (err) { alert(err.message); }
}

$("#ask-form").addEventListener("submit", (e) => { e.preventDefault(); ask($("#ask-input").value); });

// init() is called by views.js once the shell is ready.
