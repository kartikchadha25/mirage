# What ZoomInfo should build for a world where every company runs GTM agents

## The short version

**Agents will do much of the work that ZoomInfo's seats are sold for. If ZoomInfo keeps selling seats and records, its revenue shrinks as customers adopt agents. If it becomes the layer every GTM agent runs through, its revenue grows with agent activity, which grows much faster than headcount. I would make four bets to get there:**

| Bet | What ZoomInfo sells | What it changes for the business | Evidence from building Mirage |
|---|---|---|---|
| **1. Decisions as a product** | One call that answers "should we act on this account, with whom, and why", with the ZoomInfo records behind each reason | ZoomInfo sells answers priced per decision, to every company that builds agents, including ones that never buy a seat | One live decision replaced 9 calls and 211 rows (150 KB) with a 3.2 to 3.5 KB answer, in two live runs |
| **2. A control plane for GTM agents** | An identity, a budget, scopes and a purpose for each agent; consent, do-not-contact and collision rules enforced on every action; one audit trail | A new buyer (revenue operations, security, legal), and a reason to route every GTM agent through ZoomInfo | Mirage had to build its own budget, consent gate and verification rules, and two of my own agents logged each other out |
| **3. An agent truth network** | Every bounce, reply and conflict an agent sees goes back to the record it is about, and the customer earns credits for fixes | Data that gets more accurate the more agents use it, which no crawler or model can copy | ZoomInfo's feedback tool takes free text and returns no ticket; Mirage already produces structured corrections on every run |
| **4. A buyer exchange** | Buyers' agents post what they need, anonymous until they accept; ZoomInfo matches sellers, whose agents answer inside the exchange | ZoomInfo serves both sides of the deal, and declared intent replaces inferred intent | Mirage infers "why now" from Scoops; intent wasn't in the free plan at all |

Under all four sits a change in how ZoomInfo charges: price decisions and outcomes, and refund data that proves wrong.

**The ask.** Fund the four bets as one program with one owner, start each with the first steps listed under it, and judge the program on one number: accepted actions per ZoomInfo credit across agent traffic.

I built a working prototype of the customer side, **Agent Hub**, on ZoomInfo's REST API. It runs three agents for Meridian Supply (a made-up supply chain automation seller) through the four bets. The decisions and the prospecting agent run on live ZoomInfo data. The policy checks are enforced in code and covered by tests. The parts that need ZoomInfo's side (other customers corroborating a fix, credits back, the buyers in the exchange) are simulated and marked on screen. Underneath, Mirage, the account review agent I built first, still runs the full weekly review on live data.

The evidence comes from building and testing: about 650 free calls, 122 enriched people at 26 companies, and 5 AI research briefs (135 data credits, 65 AI credits). It is in `docs/live-evidence.md` and `docs/friction-log.md`.

---

## Why this matters now

**Seats shrink as agents do the work.** ZoomInfo's core revenue is seats for reps who search, export and enrich. Agents now do that searching. Analysts and GTM engineers already ask how ZoomInfo will charge when "agents don't have seats" (5 sources in my research, including Rework and Reply.io), and ZoomInfo's own self-serve tier sells credits with no seats at all. A company that once bought 40 seats for prospecting may run a few reps and many agents.

**Access to data is no longer the edge.** 10 of the 13 GTM data vendors I reviewed run a hosted MCP server with OAuth (Apollo, Clay, HubSpot, Salesforce, 6sense, Crunchbase, Cognism, Lusha, Common Room, UserGems). GTM engineers build "waterfalls" that call several providers per field and keep the best answer. In that world a single data source becomes one call among many, priced down to the cheapest.

**Agents repeat bad data at scale.** The most common complaint on every review site is stale contacts: old titles, bounced emails, people who left (14+ sources). Reviewers of the MCP make the same point about agents: a stale record in ZoomInfo is a stale record in every agent, repeated across hundreds of accounts.

**So the question for ZoomInfo is what it owns once every agent can reach every data source.** The four bets answer it. Decisions are worth more than rows and are hard to rebuild. A control plane is where a company's agents are governed. A truth network turns agent traffic into better data. An exchange adds the buyer side. Each one grows with the number of agents a customer runs, and each makes ZoomInfo harder to replace.

---

## Who the bets serve

| Who | Role | What they need |
|---|---|---|
| **Revenue operations leader** (Morgan, in the prototype) | Buyer of Agent Hub; owns the ZoomInfo contract and every GTM agent the company runs | Spend they can predict and attribute, no compliance incidents, agents that don't step on each other, proof that agents produce pipeline |
| **Account executive and SDR team** (Jordan, the SDRs) | Owners of individual agents | Agents that find the right person at the right time and never embarrass them in front of a customer |
| **GTM engineer** | Builds the agents | One stable contract, cost and errors an agent can read, fewer calls per task |
| **The agents themselves** | Call ZoomInfo on every turn | Compact answers with reasons, clear limits, a way to report what they learn |
| **Buyers at target companies** | The new side of the exchange | A way to ask for vendors without being flooded, and control over what they reveal |

---

## Bet 1. Decisions as a product

**What ZoomInfo sells.** A tool, `decide_account`, that takes a company and the seller's context and returns:
- a verdict (act now, watch, not now) with a confidence;
- the reasons, each tied to a ZoomInfo record ID and date;
- the buying committee, with a person, a state and the reason for each seat;
- the next action, and the limits of the answer.

The same engine answers for a whole book or a territory. Free when it only reads; paid when it verifies people, within a budget the caller sets.

**What I saw building Mirage.**
- A weekly review for 12 accounts takes Mirage about 45 ZoomInfo calls. For one account, a decision took 9 calls and returned 211 rows and 150 KB of raw JSON, about 38,000 tokens, which the agent then has to rank itself. The decision object was 3.5 KB (Kimberly-Clark, live, 8 December).
- Every builder writes the same logic on top: match the company, read signals, drop off-topic ones, place people in seats, decide who to verify. Mirage's engine for this is about 800 lines of code.
- The signals are good once filtered. Filtering Scoops by the seller's topics took relevance from 12% to 76% (766 Scoops unfiltered, 71 filtered, 10 accounts). The defaults don't apply it, and `enrich_company_signals` returned 12 job postings among 30 results for Kimberly-Clark.
- ZoomInfo's AI research briefs, the nearest thing to a decision today, missed or contradicted ZoomInfo's own records in 5 of 5 tests. Kimberly-Clark's brief said "No M&A risk detected" next to ZoomInfo's Scoop on its acquisition of Kenvue.
- Competitors are moving this way. Crunchbase returns acquisition and growth predictions with probabilities, 6sense returns a buying stage, Lusha ranks a buying committee. None returns a cited decision with a committee and a next action.

**What the prototype shows** (video 5:37). The Decisions screen takes any company and returns the decision from live ZoomInfo calls. It shows what the call replaced (calls, rows, bytes, tokens), the calls made under the hood, the full response an agent receives, and the tool definition an agent would call. Walmart returns "Pick a company first" with two candidates, because ZoomInfo has two exact "Walmart" records and no match score; nothing is spent until a person picks. The video shows the same failure in Mirage's review (2:27).

**Why it grows the business.**
- **New buyers.** A company building its own agents on ChatGPT, Copilot or Agentforce needs answers, and many will never buy a ZoomInfo seat. A per-decision price reaches them.
- **Higher value per call.** A decision can be priced on what it saves: an analyst's account research, or an email sent to the wrong person.
- **Lower cost to serve agents.** Fewer, smaller responses cost less to serve and less in the customer's model tokens. A third-party benchmark found the MCP cost about three times the CLI in tokens (Scalekit, citing GTM Bench v1).
- **Harder to replace.** Decisions use what only ZoomInfo sees together: Scoops, org charts, job moves, intent and, with bet 3, outcomes from every customer's agents.

**First steps** (the near-term fixes this needs):
- Research and decisions cite ZoomInfo record IDs and dates, and absence claims ("no M&A") are checked against the account's own Scoops (R1).
- Signal tools apply the org's GTM context by default, with one parameter name on both surfaces (R2).
- Match scores and accent-insensitive company search, with the parent returned beside its subsidiaries; buying-group roles by industry (R7).

**How to measure.** Share of decisions an agent or rep acts on. Precision of "act now" against later pipeline. Calls and tokens per decision. Claim-level precision against ZoomInfo's records.

**Risks.**
- *A wrong decision is worse than a missing one.* Every reason carries its record and date, the answer states its limits, and "act now" needs two kinds of signal.
- *Customers want their own logic.* The seller's context, personas and weights are inputs, and the full evidence comes back so a builder can re-rank.
- *It competes with ZoomInfo's own Copilot.* Copilot should call the same tool, so ZoomInfo's agents and its customers' agents get the same answers.

---

## Bet 2. A control plane for GTM agents

**What ZoomInfo sells.** A place where a customer registers every GTM agent it runs, whoever built it:
- **identity:** each agent gets its own credentials, owner, platform and purpose;
- **budget and scopes:** what it may call and spend each day;
- **policies:** do-not-contact, consent by region, named-account ownership, and a collision window so two agents don't contact the same person;
- **audit:** every action, allowed, held or blocked, with the rule that decided it.

ZoomInfo checks the policies when the agent calls, so a policy holds even for an agent ZoomInfo didn't build.

**What I saw building Mirage.**
- Mirage needed its own credit ledger, budget, cost estimate and receipt, because no ZoomInfo response states its cost. The balance header shows the balance from before a call's charge, so Mirage's budget once made one more paid call than it allowed.
- Requesting a token revokes the app's previous token. My hosted demo and my laptop, using the same app, logged each other out. Two agents on one app can't run side by side.
- The MCP refuses the API app's credentials and accepts only a person's sign-in, so Mirage and an assistant ran on two identities against one credit pool, with no way to tell their usage apart. GTM Studio's usage page books MCP and API enrichment on one line.
- 43% of mobiles at the enterprise accounts were do-not-call, and 16% of the enterprise committee was in the EU with no consent field. Mirage had to hold European contacts with unknown consent in code.
- Competitors have started on pieces of this: Cognism returns usage with every result, Apollo has an approval mode, Clay caps credits per rep, Common Room has an admin kill switch. No one governs a company's agents across vendors and platforms.

**What the prototype shows** (video 7:17). Agents and policies lists three agents: Jordan's account review agent, the SDR team's prospecting agent and an exchange responder. Each has an owner, a platform, scopes and a daily budget. In the stand-in run:
- the prospecting agent's email to Dana W. is blocked, because the account review agent emailed her the same day;
- its emails to three other Kimberly-Clark people are held and routed to Jordan, who owns the account;
- an opted-out person is blocked, a European contact with unknown consent is held for an intro, and a record whose email conflicts with its company is blocked;
- the agent stops verifying people when its 4-credit budget is spent.

The live run in the video shows the same pattern on real ZoomInfo people: one Kimberly-Clark person blocked because the account review agent had emailed that person that morning, three others held for Jordan, two Reckitt emails blocked after verification conflicted with the record, and four Henkel verifications held when the 4-credit budget ran out.

Turning a policy off re-checks every action, and the next policy in line still catches what it should (video 8:13). The rules are code with tests.

**Why it grows the business.**
- **A new buyer with a new budget.** Revenue operations, security and legal own agent risk. Today they have nothing to buy for it.
- **More agents through ZoomInfo.** Once a company's policies live in ZoomInfo, every new agent it deploys is registered there, which carries its data calls with it.
- **Expansion and retention.** Pricing per governed agent grows with agent count. Switching away means rebuilding every policy and the audit trail.

**First steps:**
- One app identity that works on both the API and the MCP, several live tokens per app, and errors that name the missing scope (R5).
- The cost of every call in its response, a dry-run mode, and usage split by app, agent and tool (R3).
- A contactability answer for each person (yes, no or unknown, with a reason), which the consent and do-not-contact policies need (R6).

**How to measure.** Agents registered per customer. Share of a customer's agent calls that pass through the control plane. Policy violations on agent-sent outreach. Time for a new agent to make its first approved call.

**Risks.**
- *Customers already govern agents in their agent platform.* The control plane enforces GTM-specific rules that only ZoomInfo can check (who the person is, whether they can be contacted, who else contacted them), and it exposes an API so other platforms can call it.
- *It slows agents down.* Checks run in the same call as the data request.

---

## Bet 3. An agent truth network

**What ZoomInfo sells.** A write-back channel. Every agent reports what it saw, against the record: an email bounced, the wrong person replied, the person left, the enrichment conflicts with itself, the email was delivered. ZoomInfo checks reports against other customers' agents and its own sources, updates the record, and returns credits for fixes that hold. Customers can see the status of every report.

**What I saw building Mirage.**
- Mirage produces structured corrections on every run: a record ID, a field, an outcome code and the evidence. In live mode it found a correct Kimberly-Clark contact whose email domain (kcc.com) isn't in the company's domain list, and a Reckitt contact whose email conflicts with the company.
- ZoomInfo's `submit_feedback` takes a category and free text. There is no field for a record ID or an outcome, and my test report came back with a timestamp only: no ticket and no status.
- `personHasMoved` came back "Uncertain" for all 118 people I enriched, and `contactAccuracyScore` didn't separate fresh records from stale ones (the 70–84 band had more emails and phones than the 85–89 band).
- ZoomInfo's original advantage was a contributory network: users shared contacts that kept the database current. Agents send far more messages than any user did, and each send is a fresh observation.

**What the prototype shows** (video 9:21). The Truth network screen lists every correction and confirmation from Meridian's agents, with the record, what the agent saw, and the payload ZoomInfo would receive. Steps one and two (the observation and the structured correction) are real. Corroboration by other customers, the record update and credits back are simulated and marked.

**Why it grows the business.**
- **Data that improves with use.** More agents send more reports, which make the data fresher, which makes agents work better. Waterfalls and crawlers don't get this, because they don't see outcomes.
- **An answer to the top complaint.** Stale data is the top complaint on every review site. A customer who sees a bounce turn into a fixed record and a credit has a reason to stay.
- **Better decisions.** Outcomes feed bet 1: a person who replied last week is a better champion than one whose email bounced.

**First steps:**
- `submit_feedback` takes a record ID and an outcome code, and returns a ticket ID and status (R6).
- A last-verified date and a confidence for each field, which reports would update (R6).
- A real `personHasMoved` with a date, and a watchlist call for "what changed in my book" (R4).

**How to measure.** Reports per 1,000 agent sends. Share of reports corroborated and applied. Time from a report to a record update. Bounce rate on agent outreach for customers who report against those who don't.

**Risks.**
- *Bad or gamed reports.* A fix is applied only when a second source agrees, and credits come only after it holds.
- *Privacy and contracts.* Reports carry outcomes about records ZoomInfo already holds, never message content. Customers opt in, and the terms say what is shared.

---

## Bet 4. A buyer exchange

**What ZoomInfo sells.** A place where buyers' agents post what their company needs (the problem, timing, budget band), anonymous until the buyer accepts a seller. ZoomInfo matches the request to sellers whose offering fits. The seller's agent answers inside the exchange, under the seller's policies. The buyer decides who learns their name.

**What I saw building Mirage.**
- Every "why now" Mirage finds is inferred: a Scoop about a new distribution center, a new supply chain leader. Intent wasn't in the free plan at all, and reviewers call ZoomInfo's intent too broad or late (3 sources).
- My assumption is that buyers will use agents too, to research vendors and run shortlists. When they do, the buying signal moves from "someone at this company read about warehouse automation" to "this company is asking for three vendors by June".
- My second assumption is that as agent-written outreach grows, buyers will filter it harder. A channel the buyer opts into keeps working when cold email doesn't.

**What the prototype shows** (video 10:27). Buyer exchange shows three made-up requests. Two match Meridian, and the exchange responder answers them inside the exchange. One (fleet telematics) is passed as not a fit. "Simulate the buyer accepting" reveals the made-up company and contact role. Everything on the screen is simulated and marked.

**Why it grows the business.**
- **A second side to the network.** ZoomInfo would serve buyers as well as sellers. Each new buyer makes the exchange more valuable to sellers, and the reverse.
- **The best intent signal there is.** A declared need with a budget and a date, given with consent.
- **New revenue.** Sellers pay for matched, accepted conversations, which is easier to justify than data volume.

**First steps:**
- Start on the seller side with what exists: let a seller publish its offering through GTM context and see which accounts match (R2).
- Pilot the buyer side with a small group of procurement teams before opening it.

**How to measure.** Requests posted, and the share matched and accepted. Pipeline from accepted conversations compared with outbound for the same sellers. Buyer return rate.

**Risks.**
- *A cold start on the buyer side.* Pilot with buyers who already use ZoomInfo as sellers, since most companies are both.
- *Buyer trust.* Anonymity is the default, sellers answer only inside the exchange, and the control plane's policies apply to every response.

---

## Pricing on outcomes

The four bets need a pricing model that grows with agent activity.
- **Charge for decisions,** with a free read tier, so agents call ZoomInfo first.
- **Charge for verified, contactable people,** and refund records that bounce or prove wrong within a window.
- **Return credits for corrections** that hold (bet 3).
- **Price the control plane per governed agent,** and the exchange per accepted conversation.

The prototype's Usage and billing screen prices one day both ways, with example prices. In stand-in data, today's model charged 13 credits; the outcome model charged 9, after refunding 3 records that proved wrong and returning 1 credit for a corroborated fix. In the live run in the video (10:51), today's model charged 13 credits and the outcome model 10, after refunding 2 records that conflicted and returning 2 credits for confirmed fixes, with 2 decisions at 0.5 credit each.

**What I saw.** Contact search returns `hasEmail`, and it predicted the paid enrichment result 118 of 118 times, yet enrichment still charges for people ZoomInfo knows have no email. Reviewers complain about being charged for bad data with no credit back (8 sources). Competitors charge only when data is found (Clay's data credits, Lusha's search).

**Risk.** Revenue per record falls. The bet is that volume rises more, because a customer who trusts the price lets agents run.

---

## The near-term fixes underneath

These are the problems I hit while building. Each is a first step for a bet above. In Mirage's screens, a dashed red outline tagged R1–R7 marks where each one shows up.

| # | Fix | Bet it serves | What I measured |
|---|---|---|---|
| R1 | Research and decisions cite ZoomInfo record IDs and dates | 1 | 5 of 5 AI briefs missed or contradicted ZoomInfo's own Scoops |
| R2 | Signals filtered to the seller's context by default | 1, 4 | Relevance 12% unfiltered, 76% with topic filters |
| R3 | The cost of every call in its response; dry run; usage by agent | 2, pricing | The balance header lags the charge; MCP responses state no cost |
| R4 | "What changed in my book" as one call | 1, 3 | `personHasMoved` "Uncertain" for 118 of 118; 183 searches to find 22 moves |
| R5 | One contract and one identity across API and MCP | 2 | The MCP refuses the app's key; a new token revokes the old one; about 60 deprecated parameters in one tool |
| R6 | Confidence and contactability per field; feedback with a record ID | 2, 3 | Accuracy score doesn't track freshness; feedback returns no ticket |
| R7 | Match scores, accent-insensitive search, buying groups by industry | 1 | Two exact "Walmart" records with no score; "Nestle" finds only subsidiaries; 3PL committees 12 of 24 |

The full findings for each are in `docs/live-evidence.md` and the friction log.

## Order of work

I'd sequence by what each step unlocks, without fixed dates.
1. **Identity, cost and contract first** (R5, R3). The control plane and outcome pricing both depend on knowing which agent made a call and what it cost.
2. **Cited, filtered decisions** (R1, R2, R7), then the `decide_account` tool on the MCP and API, used by ZoomInfo's own Copilot.
3. **The control plane** on top of agent identity, with contactability per person (R6).
4. **The truth network,** starting with feedback that takes a record ID and returns a ticket (R6), then corroboration and credits.
5. **The exchange,** piloted with a small group of buyers once the control plane can govern responses.

**How I would size the bets with ZoomInfo's own data.**
- The share of API and MCP traffic from agents, and its growth, against seat counts at the same customers (the case for the whole program).
- How many calls agents make per account per session; long chains of search calls are hand-built decisions (bet 1).
- Customers running more than one agent or app on the same account, and how often their tokens collide (bet 2).
- Enrichment calls that return an empty requested field, and bounce reports in support tickets (bet 3 and pricing).

## What I would not do

- **Add outreach and sequencing tools to the MCP to match Apollo.** Agents can already send email; what they lack is a reliable answer about whom to contact and whether they may.
- **Ship more AI research before it cites records.** More briefs would spread unchecked claims faster.
- **Cache ZoomInfo data to save credits.** The terms bar it, and repeat enrichment the same day is already free.
- **Build the exchange before the control plane.** Buyers will only post if they trust how sellers' agents behave.

## Assumptions

- **Seat pressure.** Agents will reduce the number of prospecting seats at many customers. I didn't measure this; ZoomInfo can, with the first sizing query.
- **Plan.** What I saw on a free-tier account holds on paid plans, except where a feature depends on the plan (intent, webhooks, Monitoring). Those findings are marked.
- **Timing.** The MCP, the REST API and the docs behaved as described on 6–8 December 2026.
- **The seller and the exchange are made up.** Meridian Supply, Morgan, Jordan, the CRM files and the buyer requests are invented. The 12 target companies, the prospects at Reckitt and Henkel, and their ZoomInfo records are real.
- **Simulated parts.** Corroboration by other customers, credits back, record updates, outcome prices and the buyer exchange are simulated in the prototype. They show how the product would work. None of their numbers is a measurement.
- **Buyers' agents.** Buyers will use agents to research vendors and will filter agent-written outreach harder (bet 4). I haven't tested either; the exchange pilot would.
- **Behavior.** Builders stop using AI research once they catch a wrong claim, and revenue operations leaders cap agent usage when cost isn't knowable. Both come from my own reactions while building.
- **Samples.** My samples show that each problem exists. They don't give rates across ZoomInfo's customers.
- **Competitors.** Their features come from public docs read on 30 November 2026. I didn't test them.

## Method and limits

- **Terms:** Scoops are ZoomInfo's curated company events. A 3PL is a third-party logistics company. GTM context is the seller profile an admin sets in GTM Studio. An MCP server lets AI agents call a service's tools.
- **Account:** a free-tier GTM Studio account, using the REST API through a Custom App and the MCP through an AI assistant's connector.
- **Samples:** 44 committee members at 11 enterprises; 31 people chosen by ZoomInfo's accuracy bands; 43 people at 16 mid-market companies; 4 people verified by the prospecting agent at Reckitt; Scoops at 10–11 accounts; 50 company names for matching; 5 AI briefs; 3 live decisions. Each figure states its n in `docs/live-evidence.md`.
- **Privacy:** the scripts keep people's data in memory and save counts only. Real people appear on screen as first name and last initial, with masked emails.
- **Not tested:** email deliverability (nothing is sent), repeat-charge rules beyond one day, webhooks, and whether ZoomInfo acts on feedback.

## Appendix: friction-log tags

The friction log was written while building, against an earlier list of 16 candidate improvements. This maps its tags to R1–R7.

| Tag in the friction log | Fix |
|---|---|
| #1 cost preview, #2 usage per call, #8 cheaper persona fields, #13 spend caps, #16 credit ledger per agent | R3 |
| #3 field confidence, #10 contactability, #11 feedback with a record ID | R6 |
| #4 match score, #7 committee tool, #9 recommendations | R7 |
| #5 watchlists and webhooks, #6 job change as a signal | R4 |
| #12 plan errors, #14 auth for agents, #15 compact responses | R5 |
| Seller-aware signals (entries 34, 46, 47, 53) | R2 |
| AI research (entries 48, 49, 53) | R1 |

Sources for market and competitor claims: the research notes behind this case, including [Rework on GTM.AI](https://resources.rework.com/news/sales-tech/zoominfo-gtm-ai-data-layer-ai-agents-sales-leader), [Reply.io on the ZoomInfo MCP](https://reply.io/blog/zoominfo-mcp/), [Clu's MCP review](https://clugtm.com/blog/2026-10-01-zoominfo-mcp-server-review), [Digital Applied](https://www.digitalapplied.com/blog/zoominfo-gtm-ai-headless-data-layer-grounding-agents-2026), [Cognism MCP](https://docs.cognism.com/docs/mcp-server), [Clay pricing](https://clay.com/blog/introducing-clays-new-pricing), [Lusha MCP](https://docs.lusha.com/mcp-docs), [People Data Labs enrichment](https://docs.peopledatalabs.com/docs/output-response-person-enrichment-api), [Crunchbase MCP](https://mcp.crunchbase.com), and the G2, TrustRadius and Capterra review pages for GTM Workspace.
