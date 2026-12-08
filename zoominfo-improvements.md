# What I would change in ZoomInfo's MCP, APIs, data and product surfaces

## The short version

**ZoomInfo's data is strong enough to run a real account-review agent. What holds agents back is what the tools do by default, what they cost, and whether the API and the MCP agree. I would fix three things first, all within a quarter:**
1. one contract across the API and MCP;
2. the cost of every call in its response;
3. AI research that cites ZoomInfo's own records.

I built Mirage, an account-review agent for a supply chain automation seller (Meridian Supply, made up for this case), on ZoomInfo's REST API. I then tested ZoomInfo's hosted MCP server through an AI assistant's connector, signed in as a person. To ground these recommendations I made about 600 free calls, enriched 118 people at 25 companies, and ran 5 AI research briefs. That used 131 of 1,100 data credits and 65 of 1,000 AI credits.

ZoomInfo's data held up better than I expected:
- every committee seat filled at 11 large enterprises;
- free search predicted which people have an email 118 of 118 times;
- the topic-filtered Scoops surfaced exactly the events this seller needs.

The seven recommendations, ranked by their impact on the account executive and the VP Sales. The sequencing section orders them by cost to build, which is why R5, the cheapest, comes first. Times in the last column are from the demo video (12:49), where each gap is shown with a dashed red R1–R7 tag.

| # | Change | Surface | Who it helps | Where it shows up in the video | Confidence |
|---|---|---|---|---|---|
| R1 | Research briefs that cite ZoomInfo's own records and state their as-of date | MCP, data | Account executive, VP Sales | 9:09, account page: the research tool's "no M&A risk" next to the Kenvue Scoop | High on the pattern (5 of 5); small sample |
| R2 | Signals filtered to what the seller sells, by default | MCP, API, data | Account executive | 7:08, account review: the topic filter that took relevance from 12% to 76% | High |
| R3 | Cost an agent and a RevOps leader can see before and after each call | API, MCP, GTM Studio | VP Sales and RevOps, builder | 6:17 the credit estimate; 8:09 people held by the budget; 10:46 every call and its cost | High |
| R4 | "What changed in my book" as one call | MCP, API, data | Account executive, VP Sales | Home and sidebar: job-change alerts tagged R4, not available | High on the gap; webhook details from docs |
| R5 | One contract across API and MCP | API, MCP | Builder, the agent | 3:31 region filters that overlap; 4:58 the MCP refuses the app's key | High |
| R6 | Confidence and contactability per field | Data, API, MCP | Account executive, VP Sales | 4:03 the kcc.com email domain; 10:08 feedback with no ticket | Medium |
| R7 | Coverage and matching where buying groups differ | Data, MCP | Account executive | 2:50 "Nestle" without the accent; 8:38 two records named Walmart | Medium |

The evidence for every claim is in `docs/live-evidence.md` (measurements) and `docs/friction-log.md` (57 dated entries), and the `evals/live_*.py` scripts rerun it. The assumptions behind the recommendations are listed in one place under [Assumptions](#assumptions).

---

## Who these recommendations serve

Mirage runs a Monday account review. It reads a rep's book, works out what changed at each account, fills a four-seat buying committee (Champion, Economic Buyer, Technical Evaluator, Security/Procurement), spends credits only on the people worth contacting, and drafts outreach a rep approves.

| Persona | Who at Meridian | What they need from ZoomInfo |
|---|---|---|
| **User** | Enterprise account executive with a 12-account book of CPG and retail companies | Signals about their product, people who still hold the role, facts they won't be embarrassed by in front of a customer |
| **Buyer** | VP Sales, with the RevOps leader who owns the ZoomInfo contract | Spend they can predict and attribute, no bounces or do-not-call violations, time saved per rep |
| **Builder** | The GTM engineer who wired ZoomInfo into Mirage | One stable contract across API and MCP, cost and errors an agent can read, docs that load |

The agent is a fourth consumer. It reads every tool schema on every turn and acts on whatever comes back, so ambiguity that a person would shrug off becomes a wrong action.

---

## R1. Research briefs that cite ZoomInfo's own records

**What I saw.** I gave ZoomInfo's `account_research` the same request for four accounts: a supply chain automation seller asks what changed in the last 90 days, with a date for each fact. I also ran `contact_research` on one executive. I checked every claim against ZoomInfo's own Scoops for the same company and window.

- **Kimberly-Clark:** "No M&A risk detected", though ZoomInfo's Scoops cover its completed acquisition of Kenvue. It also said the company has no dedicated Chief Supply Chain Officer, though ZoomInfo's news names one.
- **Procter & Gamble:** "Insufficient data for 90-day window", though ZoomInfo holds 18 on-topic Scoops for the window, including its Intelligent Distribution Center program.
- **Home Depot:** got the CEO change right but called its date "not specified". The Scoop says announced 2026-11-17, effective 2026-11-23.
- **Border States:** "No recent M&A activity detected", though ZoomInfo has its 2026-11-18 agreement to acquire Interstate Electrical Supply. It listed 2024 and 2025 moves as last-90-day changes.
- **The contact brief** confirmed the Chief Supply Chain Officer that the account brief denied, and computed her tenure from a stale as-of date.

5 of 5 briefs missed or contradicted facts that ZoomInfo's own data held. I then filled in the org's GTM context (offering, three personas, two ICPs, three competitors) and reran the Kimberly-Clark brief. It still listed a 2024 program and a March 2025 filing under "Key changes (last 90 days)". It also still said there were no supply chain initiatives, though ZoomInfo has a 2026-12-01 Scoop about Kimberly-Clark applying AI to supply planning. Each brief cost about 10–11 AI credits, shown only as a balance in GTM Studio.

**What I would change.**
- **MCP:** every claim in a brief carries the ZoomInfo record ID and date it came from, and the brief states its as-of date. Claims of absence ("no M&A", "no initiatives") are checked against the account's own Scoops before they are returned, because they are the claims a rep acts on and the easiest to check. The response states its AI-credit cost.
- **Data:** research reads the same live Scoops and news that `search_scoops` returns, so the two tools can't disagree about one account.
- **Product:** GTM Studio shows the sources under each brief, so a rep can click through before repeating a fact to a customer.

**Why ZoomInfo should care.** AI research is billed in AI credits on top of the data credits. When I found the wrong "no M&A", I stopped calling the research tool and grounded the AI model on raw Scoops, which Mirage does today. My assumption is that other builders react the same way. ZoomInfo can test that by tracking repeat use of `account_research` per org after its first week.

**Trade-off.** Grounding and checking add latency and compute per brief, and citations make the remaining errors visible to customers.

**How to measure.** Claim-level precision against ZoomInfo's own records. Share of claims with a citation. Briefs that a rep forwards or acts on.

**In the demo (9:09).** The account page shows the research tool's December 6 findings next to ZoomInfo's own Scoops for the same account. Mirage builds its "why now" from Scoops it can cite.

**Limits.** Five briefs and one prompt. That shows a pattern; it doesn't give an error rate.

---

## R2. Signals filtered to what the seller sells, by default

**What I saw.** I first measured the default feed. Across 1,633 Scoops at 11 accounts, 34% were job postings and 6% were relevant to this seller and not a job posting. I wrote that ZoomInfo had no way to tie Scoops to the seller. Testing the MCP proved that wrong: Scoop topics (Logistics / Supply Chain, Automation, Warehouse Operations) filter the feed well.

| At 10 accounts, last 90 days | Scoops read | Job postings | Matching the seller's keywords |
|---|---|---|---|
| Unfiltered | 766 | 23% | 12% |
| Topic-filtered | 71 | 0 | 76% |

So the data is there. The defaults don't use it:
- `enrich_company_signals`, the tool an agent naturally calls per account, applies no topic filter. Even with the seller's offering and ICPs filled in, 12 of the 30 Scoops it returned for Kimberly-Clark were job postings, and its most useful signal for this seller, a $35–40M spot-freight cost headwind, sat among them.
- Nothing maps the seller's context to topic IDs. A builder has to find the IDs through `lookup` and hard-code them, as Mirage now does.
- The filter is `scoopTopic` on REST and `scoopTopics` on MCP. MCP `search_scoops` can't filter by ZoomInfo company ID at all (only by ticker), so a private company can't be targeted through the MCP.
- **A Scoop's type often names its source.** Kimberly-Clark's acquisition of Kenvue is typed "Person-Based" because an executive is quoted, so a filter on the M&A type returns nothing for Kimberly-Clark. Home Depot's CEO change appears as about 8 separate Scoops.

**What I would change.**
- **MCP and API:** signal tools apply the org's GTM context by default (offering → topics, ICP → event types), with a parameter to turn it off. Use one parameter name on both surfaces. Add a company-ID filter to MCP `search_scoops`.
- **Data:** type each Scoop by the event it describes, keep "a person is quoted" as an attribute, and merge duplicate Scoops about one event into a single record with several sources.
- **Product:** when an admin fills in GTM context, show which topics it maps to and let them adjust.

**Why ZoomInfo should care.** Scoops are ZoomInfo's most differentiated "why now" data. In the default feed a rep reads about 16 Scoops to find one worth acting on. With the filter, about 3 in 4 are on topic.

**Trade-off.** Low engineering cost for the defaults. Event typing and de-duplication are data-team work.

**How to measure.** Share of surfaced signals a rep acts on. Scoops read per signal used.

**In the demo (7:08).** Mirage now passes the seller's topic IDs, reads topics as well as types, and falls back to the unfiltered feed for companies with no tagged Scoops. Before the change, Procter & Gamble's top signal was an AI molecular-discovery tool; after it, its Intelligent Distribution Center program.

---

## R3. Cost an agent and a RevOps leader can see

**What I saw.**
- The `x-usage-credit-remaining` header on a paid response shows the balance from before that call's charge. Mirage's budget trusted it and made one more paid call than a budget of 1 allowed.
- No MCP response states its cost, for data or AI credits.
- GTM Studio's Usage page books MCP and API enrichment on one "Enterprise API Person Enrich" line, with no split by surface, app, agent or tool. Its "AI credits used" tile showed 0 while the balance showed 11 used.
- Free contact search returns `hasEmail`, and it predicted the paid enrichment result 118 of 118 times. Enrichment still charges for people ZoomInfo already knows have no email.
- The real costs were simple once measured: 1 credit per new contact or company, repeats the same day free, searches free. No call can tell an agent that in advance.

**What I would change.**
- **API and MCP:** the charge for the call in the response body, data and AI credits alike. A dry-run option that returns the cost and match count without charging.
- **Pricing:** no charge when a requested field comes back empty.
- **GTM Studio:** usage split by surface, app, agent and tool, with credits shown next to the outcomes they produced.

**Why ZoomInfo should care.** Mirage's whole design (plan, budget, receipt, skip people with no email) exists because the cost of a call wasn't knowable. My assumption is that a RevOps leader caps agent usage for the same reason. Competitors already return cost per call (Cognism returns a usage object on every MCP result) or charge only when data is found (Clay's data credits, Lusha's search), per their public docs.

**Trade-off.** Charging only on found data lowers revenue per call. The `hasEmail` result shows ZoomInfo already knows when a charge buys nothing, and a buyer who finds that out caps usage.

**How to measure.** Credits per accepted action. Share of credits spent on records missing the requested field. Agent-driven consumption per account.

**In the demo.** At 6:17 the review writes a plan with a credit estimate, an upper bound Mirage has to compute itself. At 8:09 the budget holds two Kimberly-Clark people back, and people whose search result says they have no email are never enriched. At 10:46 the activity page lists every call; the receipt counts the larger of the estimate and the header change.

---

## R4. "What changed in my book" as one call

**What I saw.**
- `personHasMoved` came back "Uncertain" for all 118 people enriched.
- To find champions who moved, Mirage searched each account's former employees and checked where they work now. 4,556 senior supply chain alumni across 11 accounts, about 183 search calls, and rows with no move date or previous title. That turned up 22 moves between accounts in the same book.
- MCP `enrich_contacts` has an `employmentHistory` with dated moves, but only after a paid enrichment per person.
- ZoomInfo documents webhooks for record updates. Per its docs and third-party guides, they need the Scaling API or Monitoring entitlement, cover only records the customer enriched in the last 12 months, have no dedicated job-change event, and aren't reachable from the MCP. I couldn't test them on this plan.
- UserGems, Clay, Lusha and People Data Labs each sell "your past champion moved" as a product, per their public docs.

**What I would change.**
- **MCP and API:** a watchlist on an account list. One call returns what changed since a date: people who joined or left in the seller's personas, with the date, previous employer and new employer, plus new events. The same watchlist can push to a webhook.
- **Data:** a real `personHasMoved` value with a date, or remove the field.

**Why ZoomInfo should care.** Job changes are the "why now" signal sales teams pay specialists for, and ZoomInfo already holds the history. Renewals depend on knowing when a champion leaves.

**Trade-off.** It overlaps the Monitoring add-on. I would price it per watched account so it extends the add-on into agent use.

**How to measure.** Days from a move to an alert. Share of known moves caught.

**In the demo.** Home and the sidebar tag job-change alerts R4, not available: Mirage checks known contacts by name each week instead. The flow for a champion who moved between two accounts in the book runs only on stand-in data, because the live free plan can't show a move in one call. The README walks through it.

---

## R5. One contract across API and MCP

**What I saw.** The friction log has 57 entries; most of the builder-facing ones come down to the two surfaces disagreeing:
- Different names for the same thing (`scoopTopic` on REST, `scoopTopics` on MCP; a Scoop's type is `type` on rows and `name` in the lookup).
- Different fields. REST enrichment has `personHasMoved` and `noticeProvidedDate`; MCP enrichment has `employmentHistory`; neither has both.
- `underManagement: true` labels records the org holds on MCP and is ignored on REST (19,888 of 19,889 rows returned).
- MCP `search_contacts` carries about 60 parameters marked deprecated, which every agent loads into context on every turn.
- The API app's token gets 403 at `/mcp` without naming the missing scope, so Mirage and an assistant run on two identities against one credit pool.
- Requesting a token revokes the app's previous token, so two workers on one app log each other out.
- Searches filter on fields they don't return. Contact search filters by country but returns no country, so a person can't be placed in a region. In the video (3:31), 32 of 149 people came back under both the Europe and the North America filters (friction log entry 56 measured 17 of 114).
- Valid `jobFunction` values were rejected and then accepted on retry: 26 retries in one run.
- Documentation links on docs.zoominfo.com redirect to docs.gtm.ai pages that return 404.

**What I would change.**
- **API and MCP:** one schema, generated for both surfaces and versioned together. Return every field a search can filter on. Remove deprecated parameters from tool schemas. One app identity that works on both. Several live tokens per app. Errors that name the missing scope or plan.
- **Docs:** keep redirects working and publish the OpenAPI file and tool schemas without login.

**Why ZoomInfo should care.** This is the cheapest way to raise agent activation, and every agent built on ZoomInfo benefits.

**Trade-off.** Platform work with no new feature to announce.

**How to measure.** Time to first successful agent call. Tokens in the tool list. Number of schema differences between surfaces.

**In the demo.** At 3:31 Find audiences labels each person with the region filter that found them, because search can't say where they are. At 4:58 the MCP-only features are marked as such, because the MCP refuses the app's API key.

---

## R6. Confidence and contactability per field

**What I saw.**
- `contactAccuracyScore` covers the whole record. Picked by ZoomInfo's own score filter, the 70–84 band had more emails and phones than the 85–89 band, and validation age didn't follow the score. 54% of Director and VP records at the book accounts score 90 or above, so a "90+" gate doesn't separate a fresh email from a stale one.
- 43% of mobiles at the enterprises and 52% at the 12 mid-market companies in the last round were do-not-call. 16% of the enterprise committee was in the EU, with no consent field.
- Contact enrichment returns the employer's website but not its email domains. kcc.com, the domain Kimberly-Clark's own contacts use, is missing from the company's domain list, so a correct contact looked like a stale record until Mirage accepted email domains the CRM records.
- I reported the kcc.com gap through `submit_feedback`. The tool takes a category and free text, with no field for a record ID or an outcome, and the reply was a timestamp alone: no ticket ID or status. An agent can't report "this email bounced" against a record, or learn whether a report was used.
- People Data Labs returns a 1–10 match likelihood and a `job_last_verified` date, per its public docs.

**What I would change.**
- **Data and API:** a last-verified date and confidence for each field. A contactability answer (yes, no or unknown) with a reason code for email, phone and region. The employer's email domains on contact enrichment.
- **MCP:** `submit_feedback` takes a record ID and an outcome code (bounced, wrong person, left the company), and returns a ticket ID with a status, so what agents learn on every send flows back into field confidence and the agent can see what happened to its report.

**How to measure.** Bounce and do-not-call violation rates on agent-sent outreach.

**In the demo.** At 4:03 a verified contact's email is at kcc.com, which ZoomInfo doesn't list for Kimberly-Clark, so Mirage accepts the email domains the CRM already knows. At 10:08 the outreach page shows that the feedback tool takes free text and returns no ticket. The verification rules also hold people back from drafting when their email domain conflicts or contactability is unknown, and say why.

**Limits.** Seven or eight people per accuracy band, and Mirage sends no email, so deliverability isn't measured.

---

## R7. Coverage and matching where buying groups differ

**What I saw.**
- Enterprise committees filled 44 of 44 seats. Across 16 mid-market companies, 43 of 64. Distributors were close to enterprises (28 of 32 in the round picked by ZoomInfo's lookalike tool). Six 3PLs filled 12 of 24: their logistics leaders carry the Operations job function, which the Supply Chain and Logistics filters don't match. One distributor has a company record with 1,611 employees and no contacts.
- The `buying-groups` lookup is empty.
- 30 of 50 company names have records with the exact same name, and search returns no match score. Walmart has two exact "Walmart" records.
- Name search is accent-sensitive. "Nestle" returned 25 subsidiaries and no parent; "Nestlé" put the 271,000-employee parent first. Some names came back with letters missing ("Nestl Denmark").
- Find Similar Companies does return a score. Its top 5 were good, then it drifted into electric utilities for an electrical distributor, and it can't exclude accounts the seller already owns or the company's own subsidiaries.

**What I would change.**
- **Data and MCP:** buying-group roles by industry, so a 3PL's logistics leader counts as the Champion. Say when a company has no people matching a persona, so an agent can tell an empty company from an empty search. Match scores and accent-insensitive matching on company search, with the parent returned alongside its subsidiaries. Lookalikes that can exclude owned accounts and subsidiaries.

**In the demo.** At 2:50 a search for "Nestle" without the accent finds only subsidiaries. At 8:38 Walmart matches two records with no score, so Mirage holds it as ambiguous and asks the rep to pick. In the app, empty committee seats show the reason.

---

## Sequencing

| When | What | Who at ZoomInfo |
|---|---|---|
| **Now** (under a quarter) | R5 schema parity, scopes and tokens; R3 cost in every response; R1 citations and as-of date | Platform, AI |
| **Next** (two quarters) | R2 defaults from GTM context; the rest of R3 (dry run, usage by agent, no charge for empty fields); R4 watchlist | Platform, Data, Pricing |
| **Later** | R6 per-field confidence, contactability and feedback with a record ID; R7 industry-aware buying groups | Data |

The ZoomInfo-level metric I would watch is credits per accepted action across agent traffic. It rises when tools return noise or charge for nothing, and falls as these changes land. Under it sit time to first successful agent call, agent consumption per account, and claim precision on AI research.

**How I would size these with ZoomInfo's own data.** My samples show each problem exists; they don't show how many customers it costs. Four queries would rank them:
- the share of enrichment calls where a requested field came back empty (R3);
- repeat use of `account_research` per org after its first week (R1);
- the share of `enrich_company_signals` results that are job postings (R2);
- how often agents call the same search more than about 20 times in one session, which is the pattern of hand-built change detection (R4).

**The ask.** Put R5, cost in every response (R3) and research citations (R1) on the platform plan for the next quarter, and run the four sizing queries before committing the rest.

## What I would not do

- **Add more AI research features before R1.** More briefs would spread unverified claims faster.
- **Cache ZoomInfo data locally to save credits.** The terms bar it, and repeat enrichment is already free.
- **Add outreach and sequencing to the MCP to match Apollo.** The gaps above sit under every agent, including ZoomInfo's own, so they come first.

## Assumptions

- **Plan.** What I saw on a free-tier account holds on paid plans, except where a feature depends on the plan (intent, webhooks, Monitoring). Those findings are marked.
- **Timing.** The MCP, the REST API and the docs behaved as described on 6–7 December 2026. These surfaces change often.
- **The seller is made up.** Meridian Supply, Jordan and the CRM files are invented for the case. The 12 target companies and their ZoomInfo records are real.
- **Builder and buyer behavior.** Builders stop using AI research once they catch a wrong claim (R1), and RevOps leaders cap agent usage when the cost of a call can't be known in advance (R3). Both come from my own reaction while building, and the sizing queries in the sequencing section would test them.
- **Untested sources.** Webhook limits (R4) come from ZoomInfo's docs and third-party guides, and competitor features from their public docs. I didn't test either.
- **Samples.** The samples show that each problem exists. They don't give rates across ZoomInfo's customers.
- **Effort.** The timing in the sequencing table is my judgment from outside ZoomInfo, without knowing its codebase or roadmap.

## Method and limits

- **Terms:** Scoops are ZoomInfo's curated company events. A 3PL is a third-party logistics company. GTM context is the seller profile (offerings, personas, ideal customer profiles) an admin sets in GTM Studio.
- **Account:** a free-tier GTM Studio account, using the REST API through a Custom App and the MCP through an AI assistant's connector. Intent and webhooks aren't in this plan; findings that depend on plan are marked.
- **Samples:**
  - 44 committee members at 11 enterprises;
  - 31 people chosen by ZoomInfo's accuracy bands;
  - 43 people at 16 mid-market companies (12 picked by ZoomInfo's lookalike tool);
  - Scoops at 10–11 accounts;
  - 50 company names for matching;
  - 5 AI briefs and one before-and-after with GTM context.

  Each figure states its n in `docs/live-evidence.md`.
- **Privacy:** the scripts keep people's data in memory and save counts only. No names, emails or phones are stored in the repo.
- **Not tested:**
  - email deliverability, since Mirage sends nothing;
  - repeat-charge rules beyond one day;
  - webhooks;
  - whether ZoomInfo acts on feedback (one report was sent on 2026-12-06; the reply carried no ticket ID to follow).
- **Competitor references** come from public docs read on 2026-11-30 and weren't tested.

## Appendix: friction-log tags

The friction log was written while building, against an earlier list of 16 candidate improvements. This maps its tags to the recommendations above. The dashed red "where ZoomInfo fell short" tags in Mirage's UI use R1–R7.

| Tag in the friction log | Recommendation |
|---|---|
| #1 cost preview, #2 usage per call, #8 cheaper persona fields, #13 spend caps, #16 credit ledger per agent | R3 |
| #3 field confidence, #10 contactability | R6 |
| #4 match score, #7 committee tool, #9 recommendations | R7 |
| #5 watchlists and webhooks, #6 job change as a signal | R4 |
| #12 plan errors, #14 auth for agents, #15 compact responses | R5 |
| #11 feedback with a record ID | R6 |
| Seller-aware signals (entries 34, 46, 47, 53) | R2 |
| AI research (entries 48, 49, 53) | R1 |

Competitor sources: [Cognism MCP](https://docs.cognism.com/docs/mcp-server), [Clay pricing](https://clay.com/blog/introducing-clays-new-pricing), [Lusha MCP](https://docs.lusha.com/mcp-docs), [People Data Labs enrichment](https://docs.peopledatalabs.com/docs/output-response-person-enrichment-api), [People Data Labs changelog](https://docs.peopledatalabs.com/docs/person-changelog-api), [UserGems MCP](https://www.usergems.com/product/mcp). ZoomInfo webhooks: [Webhooks and Events](https://docs.zoominfo.com/docs/webhooks-and-events), [apis.io summary](https://apis.io/apis/zoominfo/zoominfo-monitoring-api-webhooks-api/), [Hookdeck guide](https://hookdeck.com/webhooks/platforms/guide-to-zoominfo-webhooks-features-and-best-practices).
