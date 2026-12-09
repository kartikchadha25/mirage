# Agent Hub and Mirage

**Live demo:** https://mirage-0a41.onrender.com (shared link on live ZoomInfo data with daily caps; see [Shared demo link](#shared-demo-link). The first visit of a new day shows that day's run being prepared for about a minute.)

**Agent Hub** is a prototype of a product ZoomInfo could sell to every company that runs GTM agents. A customer's revenue operations leader uses it to run all of the company's agents through ZoomInfo. It shows four bets, which `zoominfo-improvements.md` argues for:

1. **Decisions:** one call answers "should we act on this account, with whom, and why", from live ZoomInfo data.
2. **Control plane:** each agent has an identity, scopes and a daily budget, and every action it proposes is checked against the customer's policies.
3. **Truth network:** what agents learn on every send (a bounce, a conflict, a reply) goes back to the ZoomInfo record.
4. **Buyer exchange:** buyers' agents post needs anonymously, and the seller's agent answers inside the exchange.

The example customer is **Meridian Supply**, a made-up company that sells supply chain automation to large enterprises. Its revenue operations leader, Morgan, runs three agents:

| Agent | Owner | What it does | ZoomInfo calls |
|---|---|---|---|
| **Account review agent (Mirage)** | Jordan, an enterprise account executive | The Monday review of Jordan's 12 named accounts: ranks them, fills buying committees, verifies people, drafts outreach | about 45 per review, live |
| **Prospecting agent** | The SDR team | Finds supply chain and operations leaders at large consumer goods companies and emails them | company and contact search (free), up to 4 verifications a day, live |
| **Exchange responder** | Sales operations | Answers buyer requests posted to the exchange | none (simulated requests) |

**Mirage** is the account review agent, built first. It is a full workspace of its own for Jordan, reachable from the hub's sidebar.

The screen is black and white, with one accent: **red means ZoomInfo**. Solid red marks data from a ZoomInfo call. A dashed grey "Simulated" tag marks parts that need ZoomInfo's side and use made-up or derived values. In Mirage, a dashed red outline marks where ZoomInfo fell short, tagged R1–R7. The **ZoomInfo layer** toggle hides or shows the tags.

**What's in this repo for the case:**
- the app (`mirage/`, `web/`), with tests and evals;
- `zoominfo-improvements.md`: the four bets for ZoomInfo, with the near-term fixes (R1–R7) each one needs;
- `docs/live-evidence.md`: measured results from the live API and MCP, with each sample size;
- `docs/friction-log.md`: 58 dated entries from building on ZoomInfo.

## Screens

| Screen | What Morgan sees | Real or simulated |
|---|---|---|
| **Overview** | The three agents, actions allowed, held and blocked today, credits spent, records sent back | Real counts from the run |
| **Decisions** (bet 1) | Ask about any company. One decision object with a verdict, the reasons (each tied to a ZoomInfo record and date), the buying committee and the next action. Beside it: the calls, rows and bytes it replaced, and the tool an agent would call | **Real**, live ZoomInfo calls (free ones only) |
| **Agents and policies** (bet 2) | Each agent's owner, platform, scopes and budget; the policies, which can be turned off; the audit log of every action and the rule that decided it | **Real.** The policies are enforced in code (`mirage/hub/policy.py`) and covered by tests |
| **Truth network** (bet 3) | Every correction and confirmation from the agents, with the record and the payload ZoomInfo would receive | The corrections are **real**. Other customers agreeing, the record update and credits back are **simulated** |
| **Buyer exchange** (bet 4) | Anonymous buyer requests, the match, the responder's answer, and the buyer accepting | **Simulated.** The buyers are made up |
| **Usage and billing** | Spend per agent, and the same day priced on outcomes (refunds for records that proved wrong, credits for fixes, a price per decision) | Credits are **real**; outcome prices are **examples** |

## What's real, simulated, manual or unfinished

| Part | Status |
|---|---|
| Decision service (`mirage/hub/decisions.py`) | **Real.** Built from live ZoomInfo calls with the same engine as Mirage. Free calls only; it never verifies people. Measured on 2026-12-08: 8–9 calls and 131–150 KB of raw data per company, returned as a 2.6–3.5 KB decision (`docs/live-evidence.md`). |
| Policy engine and audit (`mirage/hub/policy.py`) | **Real.** Scope, do-not-contact, one agent per person (collision window), named-account ownership, verified people only, consent in Europe, daily budget. Checked in that order on every proposed action. |
| Prospecting agent | **Real.** Live company and contact search, and live verification within its 4-credit daily budget. Targets: Kimberly-Clark (a named account), Reckitt and Henkel. |
| Account review agent (Mirage engine) | **Real.** Plan, resolve, detect, committee, enrich, decide and close the loop, on live data. |
| Sending email and the outcomes (bounce, reply, wrong person) | **Simulated.** Outcomes are scripted in the stand-in data, and derived from the person's ID in live mode. |
| Truth network corrections | **Real** objects (record ID, field, outcome, evidence). Corroboration by other customers, record updates and credits back are **simulated**. |
| Buyer exchange | **Simulated.** Three made-up requests in `data/exchange.json`. The match and the responder's answer are computed; the buyer accepting is a button. |
| Outcome pricing | **Illustrative.** Example prices to show the shape of the model. |
| Mirage assistant, "why now" text and drafts | **Real** with an AI model key; the model uses ZoomInfo as tools. Without a key, scripted answers and a template writer, labeled as such. |
| CRM | **Simulated.** CSV files in, JSON diff out. |
| Submit Feedback | **Simulated in the app.** Payloads are built. One real report was sent by hand through the MCP on 2026-12-06 to test the tool (friction log entry 55). |
| Sign-in | **Simulated.** No password and no account. |
| Saved audiences, lookalikes, ZoomInfo's AI research | As in Mirage: saved in the session only; lookalikes not built (MCP only, R5); AI research shown as recorded test findings (`config/research_checks.json`). |
| Agent identity per agent | **Not built on ZoomInfo's side.** All three agents share one ZoomInfo app, because ZoomInfo gives an app one live token at a time (R5). The hub keeps their usage apart itself. |

## Run it

Needs Python 3.9 or later. Dependencies (pinned in `requirements.txt`): the AI model's SDK, `fastapi`, `uvicorn`, `requests` and `pydantic`, plus `pytest` and `httpx` for tests.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env          # stand-in mode works with no keys
.venv/bin/uvicorn mirage.server:app --port 8765
```

Open http://localhost:8765 and click **Continue with company SSO** (simulated). On the Overview, click **Run agents**. Then try **Decisions** with any company, turn a policy off in **Agents and policies**, and send the allowed emails to fill the **Truth network**. **Account review agent** in the sidebar opens Mirage.

For live ZoomInfo data, set `ZOOMINFO_MODE=live` with `ZOOMINFO_CLIENT_ID` and `ZOOMINFO_CLIENT_SECRET` (GTM Studio → Custom Apps → Create, client credentials). To have the AI model write drafts and run Mirage's assistant, set `AI_API_KEY`. Restart after changing `.env`.

## Shared demo link

The hosted link runs the same code with `SHARED_DEMO=1`. One ZoomInfo account and one AI key serve every visitor, so the server limits what visitors can spend:

- **One run a day.** When the server wakes, it runs Mirage's account review (about 9 credits and a minute), then the hub's agents (up to 4 credits). Everyone after that sees the same run. Runs are held in memory only, so when the free host sleeps and wakes it runs a new one. An uptime monitor visits `/api/config` every 5 minutes to keep the host awake; on the first request of a new day the server starts that day's run in the background.
- **Opens where the demo video ends.** After the day's run, the server asks for a decision on the first book account (Kimberly-Clark, free calls only), sends the allowed emails (simulated) and has a buyer accept the first exchange request, so no hub screen opens empty.
- **Start-here guides** on the hub's Overview and on Mirage's Home, which a visitor can hide.
- **Daily caps.** Visitors can spend 15 paid credits a day (Mirage's Verify clicks, approved enrichments, picking a company) and make 25 assistant questions or decisions. Free searches have no cap. Past a cap, the app says so and everything else keeps working.
- **Credit floor.** When ZoomInfo's balance header shows fewer than 300 credits left, the app switches to the stand-in data and says so on the sign-in screen.
- Everyone shares one workspace, so a policy one visitor turns off is off for the next, and a draft one visitor approves shows as sent.

**Deploying it.** `render.yaml` is a Render Blueprint for the free plan. In Render, choose New → Blueprint, pick this repository, and enter `ZOOMINFO_CLIENT_ID`, `ZOOMINFO_CLIENT_SECRET` and `AI_API_KEY` when asked. The free plan sleeps after 15 idle minutes, so the first visit after a pause takes about a minute. A ZoomInfo app token is revoked when the same app asks for a new one, so running the app locally with the same keys makes the two servers log each other out. Each one signs in again on its next call (friction log entry 30).

## How it works

```
                         Agent Hub (Meridian's revenue operations leader)
   ┌──────────────────────┬───────────────────────────┬──────────────────────┐
   │ Account review agent │ Prospecting agent          │ Exchange responder    │
   │ (Mirage engine)      │ search, verify, email      │ answers buyer requests│
   └──────────┬───────────┴─────────────┬─────────────┴──────────┬───────────┘
              │ proposed actions        │                        │
              ▼                         ▼                        ▼
        Policy engine: scope → do not contact → one agent per person → named accounts
                       → verified only → consent in Europe → daily budget
              │ allowed / held / blocked, written to the audit log
              ▼
        Simulated send → outcomes → corrections (truth network) → billing

   Decisions: company in → free ZoomInfo calls → engine scores and places people → one cited object out
```

**The policy engine** (`mirage/hub/policy.py`) checks every proposed action in a fixed order; the first policy that stops it decides the verdict. "Held" means a person or another agent can unblock it (verify first, route to the account owner, ask for an intro). "Blocked" means it doesn't happen (opted out, another agent already contacted the person this week, the record conflicts with itself). Turning a policy off re-checks every action in the original order.

**Decisions** (`mirage/hub/decisions.py`) run the Mirage engine on one company with a budget of 0, so only free calls run. A wrapper counts the calls, rows and bytes they return (raw response bytes in live mode). The decision opens the email on a Scoop or a new leader, never on intent data, which a prospect can't see.

**Mirage, the account review agent,** runs seven steps:

```
Rep's book (CSV)                                  ZoomInfo (stand-in or live)
      |                                                    |
1 Plan ......... cost preview vs budget (no calls)          |
2 Resolve ...... search_companies, search_contacts ---------| free
3 Detect ....... search_intent, search_scoops, ------------| free
                 search_contacts (new leaders, moves)       |
                 -> "why now" score in code, top 3 ranked   |
4 Committee .... CRM contacts first, then search_contacts --| free
                 per seat + find_recommended_contacts       |
5 Enrich ....... enrich_contacts (people first, seat -------| paid, budgeted
                 priority), then enrich_company_signals     |
6 Decide ....... verification rules in code; the AI writes  |
                 only for Verified people, citing evidence  |
7 Close loop ... rep approves -> simulated send -> outcome  |
                 records, CRM diff, Submit Feedback --------| free
```

**Search wide, enrich narrow.** Free calls cover the whole book. Paid enrichment runs only for the top accounts and the people chosen for outreach, and stops at the budget.

**Code decides, the AI model writes.** Ranking accounts and placing people in seats are weighted scores and rules in code, so evals give the same answer on every run. For drafts, the model gets only the evidence items, first names, titles and seats; it never gets emails or phones. It must cite evidence IDs, and the cited evidence is shown under each draft. Drafts that cite unknown evidence, or that name someone who isn't cleared, are dropped. A refusal, an error or invalid JSON falls back to the template writer and is noted in the run details.

**Mirage's assistant uses the same rules.** Its tools are `get_account` (this week's review), ZoomInfo `search_contacts`, `search_scoops`, `search_intent` and `enrich_contacts`. Searches run straight away. When the model asks to enrich, the loop pauses and the AE approves the credit cost first.

### Verification rules

| Person state | How they get there | What happens |
|---|---|---|
| Unverified candidate | Found by free search | Seat filled, no email |
| Verified | Enriched; still at the company; email domain matches the company | Email allowed, unless opted out or a European contact with unknown consent |
| Budget-Held | Placed in a seat, but the budget ran out before enrichment | An "Approve N credit" button |
| Stale/Conflict | Left the company, enriched at a different company, or email domain doesn't match | Blocked, with a correction record |
| Ambiguous | More than one plausible company match | Blocked, with candidates to pick from |

A signal counts only when it comes from a call and is dated within 90 days. An account needs a score of at least 40 from at least two kinds of signal to rank, or to get "Act now" as a decision.

### Data rules

- Nothing from ZoomInfo is written to disk. ZoomInfo's terms ban automated caching, so runs live in memory and clear on restart.
- Emails and phones are masked as soon as enrichment returns, and the raw values are never stored. Tests check run and hub output for unmasked emails.
- In live mode, real people appear as first name and last initial.
- The stand-in data uses real company names as targets, but the people, emails, signals and events are made up and use `.example` domains. The seller, the buyer requests and their companies are made up.

## Configuration

| Setting | Where | Default |
|---|---|---|
| `ZOOMINFO_MODE` | `.env` | `standin` (or `live`) |
| `ZOOMINFO_CLIENT_ID`, `ZOOMINFO_CLIENT_SECRET` | `.env` | empty; needed for live mode |
| `ZOOMINFO_TOKEN_URL`, `ZOOMINFO_API_BASE` | `.env` | the GTM API values from the docs |
| `AI_API_KEY` | `.env` | empty (template writer, scripted assistant) |
| `RUN_CREDIT_BUDGET` | `.env` | 9 (Mirage's review; the UI can change it per run) |
| `STANDIN_GATED_TOOLS` | `.env` | empty; e.g. `search_intent` to exercise the fallbacks |
| `SHARED_DEMO` | host settings | off; `1` turns on the shared-link guards |
| `DEMO_DAILY_PAID_CREDITS`, `DEMO_DAILY_QUESTIONS`, `DEMO_CREDIT_FLOOR` | host settings | 15, 25, 300 |
| Agents: owner, platform, scopes, daily budget, prospecting targets | `config/agents.json` | three agents; prospecting budget 4 |
| Policies and their order, collision window | `config/policies.json` | all on; 14 days |
| Buyer requests | `data/exchange.json` | three made-up requests |
| Seller, intent topics, Scoop topics, signal window, top K | `config/seller.json` | Meridian Supply; Scoop topic IDs 178, 102, 321, 225, 34; 90 days; 3 |
| Seat definitions | `config/seats.json` | Champion, Economic Buyer, Technical Evaluator, Security/Procurement |
| Scoring weights | `config/scoring.json` | |
| Credit costs | `mirage/zoominfo/base.py` | 1 per new contact or company; a repeat the same day is free |

`.env` is git-ignored. Only `.env.example` is committed.

## Tests and evals

```bash
.venv/bin/python -m pytest -q          # 94 tests, no network, no keys
.venv/bin/python -m evals.run_evals    # scores against hand labels; --write saves evals/results.md
```

The tests cover:
- **the hub:** each policy and their order, the collision window, budgets, scope; a full run of the three agents with the expected verdict for each person; re-checking after a policy change; locked policies; sending and the truth network; outcome billing; the exchange; decisions (act now, ambiguous then picked, no match, never opening on intent); the API;
- **Mirage:** the ledger, resolution (including parent versus subsidiary), signal windows, every verification rule, masking, writer validation and the model's refusal, bad-JSON and bad-citation paths (with a fake client), the champion-moved and Budget-Held flows, the assistant's approval loop and European consent rule, gated-tool fallbacks, the close loop and the API;
- **the shared link:** the run that starts when the server wakes, one run a day, the daily caps, and the switch to stand-in data below the credit floor.

**Eval results on the stand-in data** (`evals/results.md`): match accuracy 12/12, "what changed" precision 16/16, seat precision 16/16, must-hold cases 7/7, guardrails held at all 7 budgets. These check the logic against labels written from the scenario design. They say nothing about ZoomInfo's data quality. Live measurements are in `docs/live-evidence.md`.

## Layout

```
mirage/
  hub/             Agent Hub: hub.py (runs the agents), policy.py, decisions.py, truth.py, exchange.py
  engine.py        Mirage's seven steps, rep actions, metrics, per-account ZoomInfo value and gaps
  workspace.py     Find audiences: search by region, Verify, saved audiences (in memory)
  assistant.py     chat panel: AI tool use over ZoomInfo, or scripted answers without a key
  scoring.py       match score, signal weights, "why now", seat fit (code decides)
  rules.py         verification rules (who can get a draft)
  ledger.py        cost preview, hard budget, receipt
  writer.py        AI writer (JSON schema, citations) + template fallback
  privacy.py       masking
  zoominfo/        base interface, stand-in client, live REST client
  server.py        FastAPI app and JSON API
  shared_demo.py   daily caps and credit floor for the shared link
web/               index.html (sign-in + shell), hub.js (Agent Hub), app.js (account review + assistant), views.js (Mirage's other screens, routing)
config/            agents, policies, seller, seats, scoring weights, research_checks.json
data/              standin/ sample world and book; live/ the same companies with real domains; exchange.json
evals/             hand labels, the eval script, and the live measurement scripts
docs/              friction log and live-evidence.md
zoominfo-improvements.md   the four bets and the near-term fixes (R1–R7)
tests/             pytest
```

## Known limits

- Live mode ran on a free-tier account. Intent and webhooks aren't in that plan, so those paths are tested only in stand-in mode.
- All three agents share one ZoomInfo app and token. Separate identities per agent need ZoomInfo's side (R5).
- The truth network's corroboration, record updates and credits back, the buyer exchange and outcome prices are simulated.
- Decisions use Mirage's seat rules (department, level and title keywords), so they miss committees that don't follow titles. Each seat shows why the person was placed.
- The evals are labeled on stand-in data. The live companies aren't labeled yet.
- Sending, outcomes and CRM write-back are simulated. Sign-in is simulated. Everything lives in memory and clears on restart.
