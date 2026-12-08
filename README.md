# Mirage

**Live demo:** https://mirage-0a41.onrender.com (shared link on live ZoomInfo data with daily caps; see [Shared demo link](#shared-demo-link). The first visit of a new day shows that day's review being prepared for about a minute.)

Mirage is a sales workspace for an enterprise account executive (AE), built as an in-house tool on ZoomInfo's API. The story: **Meridian Supply** (a made-up startup) sells supply chain automation to large enterprises such as Kimberly-Clark, Nike, Fanatics and Walmart. Each AE reviews their own book of 12 named accounts, within a per-run credit budget that the VP Sales and RevOps set. The AE covers EMEA and North America. After a (simulated) sign-in, a sidebar leads through the day:

| Screen | What the AE does there | ZoomInfo calls |
|---|---|---|
| **Home** | Sees the book, what changed this week, drafts waiting and the real credit balance | none of its own |
| **Find audiences** (powered by ZoomInfo) | Searches supply chain, operations, procurement or IT leaders by region (EMEA, North America, APAC) and seniority at book accounts or any company; verifies a person for 1 credit; saves an audience | company and contact search (free); contact enrich (paid, one click = one credit) |
| **Account review** | The Monday review: ranked accounts, buying committees, drafts, the assistant | the full review (about 45 calls) |
| **Account page** | One account in full, plus ZoomInfo's AI research next to ZoomInfo's own Scoops (R1) | from the review |
| **Outreach** | Approves and sends drafts (simulated), sees outcomes, correction records for ZoomInfo, and CRM last-touch history | none |
| **ZoomInfo activity** | Every ZoomInfo call in the session, free and paid, with the real balance | none |
| **Settings** | Seller profile, Scoop topics, territory, data sources | none |

The AE uses the review in two ways:

- **Embedded AI.** The review runs on its own. It ranks the accounts worth a move this week, maps each buying committee, verifies people before any draft is written, and holds anything it can't verify, with the reason.
- **Conversational AI.** A chat panel on the right answers questions such as "Who runs warehouse automation at Kimberly-Clark in Europe?" It calls ZoomInfo, shows every call and its cost, and asks the AE before spending credits.

The screen is black and white, with one accent: **red means ZoomInfo**. Solid red marks data that came from a ZoomInfo call, and the header's red dot pulses while a call is in flight. A dashed red outline marks where ZoomInfo fell short, tagged with the matching recommendation (R1–R7) in `zoominfo-improvements.md`. The sidebar lists ZoomInfo capabilities as used live, not in plan, MCP-only or not used. The **ZoomInfo layer** toggle hides or shows the gap markers.

**What's in this repo for the case:**
- the app (`mirage/`, `web/`), with tests and evals;
- `zoominfo-improvements.md`: what I would change in ZoomInfo's MCP, APIs, data and product surfaces (R1–R7);
- `docs/live-evidence.md`: measured results from the live API and MCP, with each sample size;
- `docs/friction-log.md`: 57 dated entries from building on ZoomInfo.

> **Status, 6 December 2026.** The app runs in two modes. **Live** calls ZoomInfo's REST API with the account's own client credentials: company search, contact search, Scoops, contact recommendations and (after approval) contact enrichment. A full review is about 45 calls, all free except the budgeted enrichments. **Stand-in** uses made-up people and events on `.example` domains, for tests and for the demo cases the live free plan can't show (intent is not in the free plan; a champion moving between two accounts in the book). Measured results from the live calls are in `docs/live-evidence.md`.

## What's real, simulated, manual or unfinished

| Part | Status |
|---|---|
| Engine: plan, resolve, detect, committee, enrich, decide, close the loop | **Real.** Runs end to end. |
| Credit ledger, budget enforcement, run details | **Real.** |
| Verification rules and gating (no draft unless Verified; no cold email to a European contact with unknown consent) | **Real.** Covered by tests. |
| Scoring and ranking (in code, not by the LLM) | **Real.** Weights are in `config/scoring.json`. |
| "What ZoomInfo provided" and "where it fell short" per account | **Real.** Computed in code from what happened in the run (`Run._annotate`). |
| Assistant | **Real** with an AI model key: the model uses ZoomInfo as tools. Without a key it answers a few question shapes from code, labeled "Scripted". |
| "Why now" text and drafts | **Real** with an AI model key. Without one, a template writer is used and labeled. |
| ZoomInfo data | **Live or stand-in**, set by `ZOOMINFO_MODE`. Live reads ZoomInfo's API. Stand-in uses sample data in `data/standin/world.json`, which is not ZoomInfo data. |
| Live ZoomInfo REST client (`mirage/zoominfo/rest.py`) | **Real.** Checked against a live free-tier account on 2026-12-06: token, company search, contact search, Scoops search and contact recommendations. Intent returns "not in plan" on the free tier. Contact enrich, company enrich and Scoops enrich ran live on 2026-12-06: 118 people and 11 companies, 130 credits through the API. Scoops are filtered to the seller's ZoomInfo Scoop topics (`scoop_topic_ids` in `config/seller.json`), with the unfiltered feed as a fallback. Measured results are in `docs/live-evidence.md`. |
| CRM | **Simulated.** CSV files in, JSON diff out. Nothing is written to a CRM. |
| Sending email and the outcomes (bounce, reply, wrong person) | **Simulated.** Outcomes are scripted in the sample data. |
| Submit Feedback | **Simulated in the app.** Payloads are built. The stand-in logs them; the REST client doesn't send them (it's an MCP tool). One real report was sent by hand through the MCP on 2026-12-06 to test the tool (friction log entry 55). |
| Approving drafts, credits and company picks | **Manual.** The AE clicks. |
| Sign-in | **Simulated.** No password and no account; it only opens the workspace. |
| Find audiences | **Real.** Live company and contact search by region (free) and Verify (1 credit per click). Rows are labeled with the region filter that found them, because search doesn't return a person's country; 15% of people came back under two regions (friction log entry 56). |
| Saved audiences | **In this session only.** Saving to the ZoomInfo org is an MCP tool. I used the MCP while building, but the app can't call it live: the MCP refuses the app's API key and accepts only a person's sign-in (R5). |
| AI research vs Scoops (account page) | **Recorded.** Our written findings from testing ZoomInfo's `account_research` through the MCP on 2026-12-06 (`config/research_checks.json`). Not a live call. |
| Lookalike companies, ZoomInfo audiences | **Not built.** Shown as MCP-only, with the test results, because the REST app gets 403 at the MCP (R5). |
| Seller profile | **Mirage's own.** `config/seller.json` describes the made-up seller and its ZoomInfo Scoop topics. ZoomInfo's GTM context was filled in for this seller as a test on 2026-12-06 and didn't change ZoomInfo's results (friction log entry 53), so Mirage keeps its own profile. |

## Run it

Needs Python 3.9 or later. Dependencies (pinned in `requirements.txt`): the AI model's SDK, `fastapi`, `uvicorn`, `requests` and `pydantic`, plus `pytest` and `httpx` for tests.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env          # stand-in mode works with no keys
.venv/bin/uvicorn mirage.server:app --port 8765
```

Open http://localhost:8765, click **Continue with company SSO** (simulated), then **Account review → Run review** with credits at 9, or **Find audiences → Search ZoomInfo**.

To have the AI model write drafts and run the assistant, set `AI_API_KEY` in `.env` and restart.

## Shared demo link

The hosted link runs the same code with `SHARED_DEMO=1`. One ZoomInfo account and one AI key serve every visitor, so the server limits what visitors can spend:

- **One review a day.** The server starts the account review as soon as it wakes (about 9 credits and a minute), and Home shows it being prepared. Everyone after that sees the same run. It is held in memory only, like every run, so when the free host sleeps and wakes, it runs a new one. An uptime monitor visits `/api/config` every 5 minutes to keep the host awake; on the first request of a new day the server starts that day's review in the background.
- **A start-here guide.** Home shows a three-step guide (Account review, Find audiences, Outreach) that a visitor can hide.
- **Daily caps.** After the review, visitors can spend 15 paid credits a day (Verify clicks, approved enrichments, picking a company) and ask 25 assistant questions. Free searches have no cap. Past a cap, the app says so and everything else keeps working.
- **Credit floor.** When ZoomInfo's own balance header shows fewer than 300 credits left, the app switches to the stand-in data and says so on the sign-in screen. That way the link keeps working after the live credits are used.
- Everyone shares one workspace, so a draft one visitor approves shows as sent for the next.

**Deploying it.** `render.yaml` is a Render Blueprint for the free plan. In Render, choose New → Blueprint, pick this repository, and enter `ZOOMINFO_CLIENT_ID`, `ZOOMINFO_CLIENT_SECRET` and `AI_API_KEY` when asked. The free plan sleeps after 15 idle minutes, so the first visit after a pause takes about a minute. A ZoomInfo app token is revoked when the same app asks for a new one, so running the app locally with the same keys makes the two servers log each other out. Each one signs in again on its next call (friction log entry 30).

## What to look at in the demo

The journey: sign in → **Home** → **Find audiences** (search EMEA and North America, verify one person, save the audience) → **Account review** → an **Account page** → **Outreach** → **ZoomInfo activity**. The steps below walk the review itself in stand-in mode.

1. **The list.** Five accounts need attention: three ranked, plus two that need a decision. The other seven sit under "other accounts with no strong reason this week".
2. **Kimberly-Clark (#1).** A new Chief Supply Chain Officer, plans for two European distribution centers, and research on warehouse automation. All four seats are verified, with four drafts to approve.
3. **Fanatics (#2) and Nike (#3): the champion move.**
   - Fanatics' champion, Elena Brooks, has left. The card shows **Single-threaded**, blocks the email to her old address, and fills the Champion seat with a named replacement.
   - She joined Nike, which is also in the book, so Nike moves up. Re-engaging her needs **your approval for 1 credit**. Approve it and a draft appears.
   - Nike's Technical Evaluator is **Budget-Held**. Approve 1 credit and enrichment shows her email still at a past employer, so she moves to **Stale/Conflict** and a correction record is created.
4. **Walmart: ambiguous.** ZoomInfo returns two companies named Walmart (United States and Canada). Nothing is enriched until you pick. Pick the US company and the review runs for it: it ranks #4 and its people are Budget-Held, because the budget is spent.
5. **Meta Reality Labs: wrong level.** The domain matches Meta Platforms as a whole, and there's no record for the division, so the company-wide signals (a data center campus) don't rank it.
6. **The assistant.** Click "Who runs warehouse automation at Kimberly-Clark in Europe?"
   - The trace shows a free ZoomInfo search that finds three people, then asks before spending 3 credits.
   - Approve it. Oliver Grant (UK) is verified and gets a draft. Katrin Vogel (Germany) is verified, but ZoomInfo returns no consent basis, so the tool suggests an intro instead of an email. Sofia Marchetti's email is at a past employer, so she's held and a correction is recorded.
7. **ZoomInfo layer.** On by default: solid red marks what ZoomInfo provided, dashed red marks where it fell short (R1–R7). The toggle in the header hides the gap markers.
8. **Send and run details.** Approve drafts, then **Send approved** (simulated). Tomas Reyes's email bounces and becomes a correction. **Run details** shows the plan, every call with estimated and charged credits, the guardrails, the corrections, the Submit Feedback payloads and the CRM diff.
9. **Gated tools.** Set `STANDIN_GATED_TOOLS=search_intent,find_recommended_contacts` and restart. The run completes on Scoops, job changes and new leaders, and run details show "not in plan".

## How it works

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

**Code decides, the AI model writes.** Ranking accounts and placing people in seats are weighted scores and rules in code, so evals give the same answer on every run. For drafts, the model gets only the evidence items, first names, titles and seats; it never gets emails or phones. It must cite evidence IDs, and the cited evidence is shown under each draft so the AE can check it before approving. Drafts that cite unknown evidence, or that name someone who isn't cleared, are dropped. A refusal, an error or invalid JSON falls back to the template writer and is noted in the run details.

**The assistant uses the same rules.** Its tools are `get_account` (this week's review), ZoomInfo `search_contacts`, `search_scoops`, `search_intent` and `enrich_contacts`. Searches are free and run straight away. When the model asks to enrich, the loop pauses and the AE sees the credit cost with Approve and Not now buttons; only then does the paid call run. Code then applies the verification rules and writes drafts for people who pass. The model sees names, titles, countries and states, never emails or phones. If the model is unreachable, the question is answered in scripted mode and the answer says so.

### Verification rules

| Person state | How they get there | What the card shows |
|---|---|---|
| Unverified candidate | Found by free search | Seat filled, no draft |
| Verified | Enriched; still at the company; email domain matches the company | A draft. Contactable shows yes, no or unknown. "No" (opted out) blocks the draft. |
| Budget-Held | Placed in a seat, but the budget ran out before enrichment | An "Approve N credit" button |
| Stale/Conflict | Left the company, enriched at a different company, or email domain doesn't match | Blocked, with next steps and a correction record |
| Ambiguous | More than one plausible match | Blocked, with candidates to pick from |

A Verified person can still be blocked: an opt-out blocks the draft, and a European contact whose consent status is unknown gets "ask for an intro" instead of a draft.

A signal counts only when it comes from a call and is dated within 90 days. Otherwise it's marked Insufficient Signal and adds nothing. An account needs a score of at least 40 from at least two kinds of signal to rank.

### Data rules

- Nothing from ZoomInfo is written to disk. ZoomInfo's terms ban automated caching, so runs live in memory and clear on restart.
- Emails and phones are masked as soon as enrichment returns, and the raw values are never stored. A test checks the whole run output for unmasked emails.
- People outside the review (a former champion at a new company, people the assistant finds) are never enriched automatically. The AE approves the credit.
- The sample data uses real company names as targets, but the people, emails, signals and events are made up and use `.example` domains. The seller is made up. In live mode, `data/live/accounts.csv` has the same companies with their real domains.

## Configuration

| Setting | Where | Default |
|---|---|---|
| `ZOOMINFO_MODE` | `.env` | `standin` (or `live`) |
| `ZOOMINFO_CLIENT_ID`, `ZOOMINFO_CLIENT_SECRET` | `.env` | empty; needed for live mode (GTM Studio → Custom Apps → Create, client credentials) |
| `ZOOMINFO_TOKEN_URL`, `ZOOMINFO_API_BASE` | `.env` | the GTM API values from the docs |
| `AI_API_KEY` | `.env` | empty (template writer) |
| `RUN_CREDIT_BUDGET` | `.env` | 9 (the UI can change it per run) |
| `STANDIN_GATED_TOOLS` | `.env` | empty |
| `SHARED_DEMO` | host settings | off; `1` turns on the shared-link guards below |
| `DEMO_DAILY_PAID_CREDITS`, `DEMO_DAILY_QUESTIONS`, `DEMO_CREDIT_FLOOR` | host settings | 15, 25, 300 |
| Seller, intent topics, Scoop topics, signal window, top K | `config/seller.json` | Meridian Supply; Supply Chain Automation, Warehouse Automation, Demand Planning; Scoop topic IDs 178, 102, 321, 225, 34; 90 days; 3 |
| Seat definitions and enrichment priority | `config/seats.json` | Champion (supply chain or operations director/VP), Economic Buyer (C-level), Technical Evaluator (IT), Security/Procurement |
| Scoring weights | `config/scoring.json` | |
| Credit costs | `mirage/zoominfo/base.py` | 1 per new contact or company; a repeat the same day is free (measured live on 2026-12-06) |

`.env` is git-ignored. Only `.env.example` is committed.

## Tests and evals

```bash
.venv/bin/python -m pytest -q          # 84 tests, no network, no keys
.venv/bin/python -m evals.run_evals    # scores against hand labels; --write saves evals/results.md
```

The tests cover:
- the ledger: no paid call that doesn't fit, and estimate versus charge;
- resolution, including parent versus subsidiary;
- signal windows and weak versus strong "why now";
- every verification rule;
- masking;
- writer validation, plus the model's refusal, bad-JSON and bad-citation paths (with a fake client);
- the champion-moved flow across two accounts, the Budget-Held flow, picking an ambiguous company, and the division flag;
- the assistant: approval before any paid call, the European consent rule, declining, and the model's tool loop and error fallback (with a fake client);
- gated-tool fallbacks;
- the close loop;
- the API;
- the shared-link guards: the review that starts when the server wakes, one review a day, the daily caps, and the switch to stand-in data below the credit floor.

The guardrails are checked at budgets from 0 to 60.

**Eval results on the stand-in data** (`evals/results.md`): match accuracy 12/12, "what changed" precision 16/16, seat precision 16/16, must-hold cases 7/7 (including two from the assistant), guardrails held at all 7 budgets.

These scores check the **logic** against labels written from the scenario design. They say nothing about ZoomInfo's data quality, because the data was built to test the logic. The real test is the same labels on public companies in live mode (`data/live/accounts.csv`).

## Going live (checklist)

1. Done 2026-12-06: client ID and secret in `.env` (created in GTM Studio under Custom Apps, client credentials).
2. Done: token flow, company search, `User-Agent` and response shape confirmed.
3. Done: contact search, Scoops (with topic filters), recommendations and lookups fixed from real responses. Intent is not in the free plan. Company-signal enrichment ran live (it returned the same rows as Scoops search).
4. Done in `docs/friction-log.md` (entries 11-57) and `docs/live-evidence.md`: cost, coverage, freshness, email domains, accuracy bands, mid-market coverage by segment, job changes, Scoop relevance with and without topic filters, account matching, response size, the MCP server and ZoomInfo's AI research tools. The evidence comes from 118 enriched people, about 600 free calls and 5 AI research briefs (131 data credits, 65 AI credits). Reproduce with `evals/live_free_checks.py` (free), and `evals/live_evidence.py`, `evals/live_evidence_round2.py` and `evals/live_evidence_round3.py` (all three spend credits).
5. Done 2026-12-07: the demo video was recorded in live mode, with contact details masked. Still open: label the 12 companies in `data/live/accounts.csv` and run the evals on them.

## Layout

```
mirage/
  engine.py        the seven steps, rep actions, metrics, per-account ZoomInfo value and gaps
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
web/               index.html (sign-in + shell), app.js (account review + assistant), views.js (other screens)
config/            seller, seats, scoring weights, research_checks.json (recorded R1 findings)
data/standin/      sample world + the AE's book;  data/live/  the same companies with real domains
evals/             hand labels, the eval script, and the live measurement scripts (live_free_checks.py free; live_evidence*.py paid)
docs/              friction log and live-evidence.md (measured results from the live API and MCP)
zoominfo-improvements.md   recommendations to ZoomInfo (R1–R7)
tests/             pytest
```

## Known limits

- Live mode ran on a free-tier account. Intent and webhooks aren't in that plan, so those paths are tested only in stand-in mode.
- Free repeat enrichment was checked within one day only.
- The evals are labeled on stand-in data. The live companies aren't labeled yet (checklist item 5).
- Seat placement uses department, level and title keywords. It will miss committees that don't follow titles. Hovering a seat shows why each person was placed.
- The scripted assistant understands only a few question shapes. Open questions need the AI model key.
- The assistant's conversation is kept in memory with the run and clears on restart.
- Sending, outcomes and CRM write-back are simulated.
- Sign-in is simulated. Saved audiences and Find audiences results live in memory and clear on restart.
- Find audiences shows up to 25 people per company and region (one page of ZoomInfo's search).
