# Live evidence: what ZoomInfo's API returned for a real account review

Measured on 6 December 2026 against a free-tier ZoomInfo account: the REST API through a GTM Studio Custom App (client credentials), and the hosted MCP server through an AI assistant's ZoomInfo connector (user sign-in). These numbers are the evidence base for `zoominfo-improvements.md`. Each section says how it was measured.

**Samples.**
- **Committees (round 1):** the live book has 12 real target accounts (`data/live/accounts.csv`). 11 resolved to a ZoomInfo company; Walmart stayed ambiguous. Mirage filled 4 buying-committee seats at each (Champion, Economic Buyer, Technical Evaluator, Security/Procurement): 44 people, all enriched.
- **Accuracy bands (round 2):** 23 Directors and VPs at 10 of the book accounts, picked by ZoomInfo's own `contactAccuracyScore` filter in three bands (70–84, 85–89, 90–99), at most 2 per company per band. Plus 8 people that free search said have no email.
- **Mid-market (round 2):** Mirage's committee at four US logistics and distribution companies with 750–1,900 employees, chosen from ZoomInfo's own company search to fit the seller's buyers: Holman Logistics, Keller Logistics Group, Border States and Animal Supply.
- **Mid-market (round 3):** 12 more US companies picked by ZoomInfo's own Find Similar Companies tool, so the sample isn't hand-picked: the 8 closest same-size peers of Border States that are distributors (electrical and building products) and 4 same-size peers of Keller Logistics (3PLs). 35 people enriched.
- **Free checks:** job-change searches and all 90-day Scoops at the 11 accounts, Scoops with and without ZoomInfo's topic filter at 10 accounts, and name-only matching for 50 more supply-chain companies.
- **AI research (MCP):** ZoomInfo's `account_research` on 4 accounts and `contact_research` on 1 person, each checked claim by claim against ZoomInfo's own Scoops for the same company and window.

**Spend.** 131 data credits (1,100 → 969): 55 in round 1 (including two small test runs and a pilot), 40 in round 2, 1 through the MCP, 35 in round 3. AI credits: 65 of 1,000, all on the MCP's AI tools (about 10–11 per research brief).

**Method.** `evals/live_evidence.py` (round 1), `evals/live_evidence_round2.py`, `evals/live_evidence_round3.py` and `evals/live_free_checks.py` rerun everything; the first two spend credits. Each reads the exact charge for a batch from a free call made right after it (the usage header on the paid response itself runs one call behind; see "Cost"). The scripts keep people's data in memory only and write counts. No names, emails, phones or titles are stored in this repo.

**Limits.** These are small samples: 44 committee members at 11 large enterprises (chosen by Mirage's seat scoring), 31 people chosen by accuracy band, and 43 at 16 mid-market companies. The AI research check covers 5 briefs. Nothing here measures whether an email actually delivers, because Mirage sends nothing. "Repeat enrich is free" was tested within one day only. Scoops enrich showed no data-credit charge; this account can't see whether it draws on another credit pool. The rates below describe this sample. They are a reason to measure at scale, not a claim about ZoomInfo's whole database.

## Cost

| What | Records | Credits | Per record |
|---|---|---|---|
| Contact enrich, people not enriched before | 84 | 84 | 1 |
| Contact enrich, people already enriched that day | 42 | 0 | 0 |
| Company enrich (`domainList`), companies not enriched before | 11 | 11 | 1 |
| Company enrich, companies already enriched that day | 3 | 0 | 0 |
| Scoops enrich (3 companies, 30 scoops) | 30 | 0 | 0 |
| All searches, lookups and recommendations (about 200 calls) | | 0 | 0 |

- **The usage header lags one call.** `x-usage-credit-remaining` on a paid response shows the balance before that call's charge. Mirage's first budget-1 run trusted it and spent 2 credits. The fix counts the larger of the estimate and the header change, and confirms with a free call afterwards.
- **No charge is reported per call or per record.** Every number in the table above was worked out by reading the balance before and after each batch.
- **Scoops enrich returned the same scoops as free Scoops search** (Kimberly-Clark: 49 total in both) and charged nothing. Its request rejects any `outputFields` list with "Invalid field requested", though contact and company enrich require one.

## Was the enrich worth paying for?

| Measure | Result |
|---|---|
| Match status | 44 of 44 `FULL_MATCH` |
| Email returned | 41 of 44 (93%) |
| Free search `hasEmail` predicted the paid email result | 44 of 44 here; **83 of 83** across both rounds (68 true → email, 15 false → no email) |
| Paid for with no email returned | 3 of 44 (7%), all predicted by free search |
| Direct phone returned | 23 of 44 (52%) |
| Mobile phone returned | 37 of 44 (84%) |
| Mobile flagged do-not-call | 14 of 37 mobiles (38%); 27 of 63 (43%) across both rounds |
| Direct phone flagged do-not-call | 1 of 23 |
| Position start date returned | 43 of 44 (free search returns none) |
| Employer on the enrich record = the company Mirage resolved | 44 of 44 |
| Title on enrich differs from title on free search | none found |

- **`hasEmail` is a perfect free predictor in this sample.** An agent that checks it first saves 7% of contact-enrich spend at no loss. Mirage now does: the right person keeps the seat, no credit is spent, and the rep is told to ask for an intro.
- **Enrich adds the start date and contact details, nothing more about identity.** Employer was already right on free search for all 44, and no title changed between search and enrich.

## Freshness and confidence

| Measure | Result |
|---|---|
| `contactAccuracyScore` when an email came back | median 94 (range 90–99, n=41) |
| `contactAccuracyScore` when no email came back | median 92 (range 91–93, n=3) |
| Days since `validDate` | median 60, range 6–314 |
| Days since `lastUpdatedDate` | median 22, range 1–166 |
| `personHasMoved` | "Uncertain" for 44 of 44 |

- **The accuracy score barely varies here, partly by design:** Mirage's seat scoring gives a small bonus at 90 or above, so it favors high-scoring people, and every seated person scored 90 or above. That shows the score isn't a useful gate *after* selection, not that ZoomInfo's records are mostly 90+. The score is for the whole record. It doesn't say which field (title, email, phone) is weak.
- **`personHasMoved` gave no signal.** It came back as the string "Uncertain" for every person; it is not a boolean. An agent built for job-change detection can't use it.
- **One record was last validated 314 days ago** while its accuracy score was still 90 or above. Validation age and accuracy score don't line up.

## Email domains

| Measure | Result |
|---|---|
| Email domain = the company website domain | 34 of 41 emails |
| Email domain differs from the website | 7 of 41 (17%) |
| ...but is in the company's `domainList` (company enrich) | 5 of 7 (Fanatics ×4, Meta fb.com ×1) |
| ...and is **not** in `domainList` | 2 of 7 (Kimberly-Clark, kcc.com) |
| `domainList` size per company | 6 to 235 domains (median 53) |

- Contact enrich returns the employer's website but not its email domains. A rule of "email domain must match the employer" wrongly flags 17% of correct contacts in this sample.
- Checking that costs another credit per company, and a company enrich response is about 10,700 tokens for 11 companies, mostly long domain lists.
- **Even then it misses:** kcc.com, the domain Kimberly-Clark's own ZoomInfo contacts use, is not in Kimberly-Clark's `domainList`. Mirage accepts domains the CRM records for the account (kcc.com is set in `data/live/accounts.csv`).

## Contactability

| Measure | Result |
|---|---|
| `withinEu` true | 7 of 44 (16%) |
| `noticeProvidedDate` present | 39 of 44 |
| Email opt-out or consent-basis field | none available on contact enrich |

For 16% of the committee, the agent can't tell whether a cold email is allowed. Mirage routes them to "ask for an intro".

## Response size and speed (per call, median)

| Endpoint | Calls | Rows | Tokens (est., bytes ÷ 4) | Latency |
|---|---|---|---|---|
| Company search | 29 | 1 | 113 | 193 ms |
| Contact search | 143 | 12 | 2,214 | 229 ms |
| Scoops search | 11 | 25 | 4,045 | 225 ms |
| Contact recommendations | 11 | 25 | 5,853 | 862 ms |
| Contact enrich | 12 | 4 | 764 | 316 ms |
| Company enrich (`domainList`) | 1 | 11 | 10,741 | 305 ms |
| Scoops enrich | 3 | 10 | 1,728 | 262 ms |

- **A committee for one account takes about 13 contact searches** (one per department per seat, plus new-leader checks) plus one recommendations call. That's roughly 35,000 tokens before an agent has decided anything.
- Contact recommendations are the slowest and largest response, and they carry no names. They can only boost people that search also finds.
- Valid `jobFunction` filters were rejected and then accepted on retry 4 times in this run (6 of 44 calls in an earlier one).

## Does the accuracy score mean anything? (round 2)

People were picked by ZoomInfo's own `contactAccuracyScore` filter, not by Mirage, so this corrects the selection bias in round 1.

| Score band (Directors and VPs at 10 book accounts) | People in ZoomInfo | Enriched | Email | Direct phone | Days since `validDate` (median) | Days since `lastUpdatedDate` (median) |
|---|---|---|---|---|---|---|
| 70–84 | 12,154 | 7 | 7 of 7 | 6 of 7 | 72 (max 923) | 22 |
| 85–89 | 8,727 | 8 | 5 of 8 | 1 of 8 | 144 | 45 |
| 90–99 | 23,977 | 8 | 7 of 8 | 6 of 8 | 93 | 13 |

- In this sample the score didn't line up with any measurable field: the lowest band had the most emails and phones, and the middle band had the oldest validation dates. ZoomInfo describes the score as "the likelihood that a contact is reachable and still employed"; that can't be checked here without sending mail, and `personHasMoved` was "Uncertain" for all 31 people again.
- 54% of Director/VP records at these accounts score 90 or above, so a "90+" gate keeps half the database and doesn't say which field to trust.
- With 7 or 8 people per band this is a direction, not a result. It's enough to say an agent can't use the score as a send/no-send gate today.

**People that free search marked `hasEmail: false`** (8, paid deliberately): none had an email (8 of 8), 4 had a mobile, 3 were in the EU, and the median validation was 251 days old. Across all three rounds `hasEmail` predicted the paid result 118 of 118 times.

## Does coverage hold at mid-market companies? (round 2)

| Company (employees) | ZoomInfo contacts | Senior supply chain or logistics contacts | Seats Mirage filled |
|---|---|---|---|
| Border States (1,900) | 2,339 | 15 | 3 of 4 |
| Keller Logistics Group (750) | 215 | 0 (11 senior people sit in Operations) | 3 of 4 |
| Holman Logistics (1,400) | 259 | 0 (21 senior people sit in Operations) | 2 of 4 |
| Animal Supply (1,611) | **0** | 0 | 0 of 4 |

- Mirage filled 8 of 16 seats at mid-market companies, against 44 of 44 at the enterprises. The 8 it found were good: all had an email that matched the employer's website, and validation was fresher (median 45 days).
- **Animal Supply has a company record with 1,611 employees and no contacts at all.** Searching its name returns Petco Animal Supplies first.
- At both 3PLs, no Director-or-above contact carries the Supply Chain or Logistics job function. Their logistics leaders are filed under Operations. A committee search built on job function finds nobody at the companies where everyone works in logistics.

**Round 3: 12 more mid-market companies, picked by ZoomInfo's lookalike tool.** All 12 resolved to the intended company from name and website.

| Segment | Companies | Seats filled | Companies with no seats |
|---|---|---|---|
| Distributors (electrical and building products, 1,000–5,000 employees) | 8 | 28 of 32 (88%) | 0 |
| 3PLs (500–1,000 employees) | 4 | 7 of 16 (44%) | 1 |
| All 16 mid-market companies, rounds 2 and 3 | 16 | 43 of 64 (67%) | 2 |

- **The gap is about 3PLs and smaller companies, not mid-market in general.** Mid-market distributors came close to the enterprises (88% against 100%). Across rounds 2 and 3, the six 3PLs filled 12 of 24 seats: the Economic Buyer and Champion seats were the ones left empty, the same pattern as the job-function finding above.
- The 35 people seated were good: every enriched person's employer matched the account (35 of 35), 31 had an email, and `hasEmail` predicted the paid result 35 of 35 times. 14 of 27 mobiles (52%) were do-not-call. `personHasMoved` was "Uncertain" for all 35.
- The `jobFunction` filter flaked again: 26 retries in this run (see friction log #17).

## Can an agent see what changed? (free)

Job changes are the main "why now" signal in Mirage's workflow (a champion leaves one account for another).

| Measure (senior supply chain people, 11 accounts) | Result |
|---|---|
| Former employees findable with `companyPastOrPresent: past` | 4,556 (23 at Fanatics to 1,133 at Procter & Gamble) |
| ...who started a new role in the last 90 days (`positionStartDateMin`) | 39 |
| ...now at another account in the same book, found in the first 100 per account | 22 (e.g. Procter & Gamble → PepsiCo: 4) |
| New senior supply chain leaders at the accounts, last 90 days | 11 |
| Job-change Scoops (Left Company, New Hire, Executive Move, Promotion, Lateral Move), 90 days | 66 of 1,633 Scoops |
| `personHasMoved` on enrich | "Uncertain" for all 83 people enriched |

- **The data exists, but not as a signal.** An agent can find champions who moved by searching each account's alumni and checking where they work now. Covering all 4,556 takes about 183 search calls, and each row has no move date, previous title or "left on" field.
- **`underManagement` doesn't show what the org already holds.** At Kimberly-Clark it returned 19,888 contacts with the filter and 19,889 without; this org had enriched 4 there. An agent can't ask "which of my records changed?"

## Are the signals worth reading? (free)

All Scoops published in the last 90 days at the 11 accounts: 1,833 (1,633 read; two accounts capped at 200).

| Type | Share of 1,633 |
|---|---|
| Open Position (job postings) | 34% |
| Person-Based | 29% |
| Earnings | 14% |
| Everything else (Project, Product Launch, Pain Point, Facilities, Partnership, job changes and more) | 23% |

- 153 (9%) mentioned the seller's topics (supply chain, warehouse, distribution, automation and similar keywords); 103 (6%) of those weren't job postings. At Fanatics, 141 of 173 Scoops (82%) were job postings.
- So a rep or agent reading the default feed goes through about 16 Scoops to find one relevant to this seller. The relevance test is a keyword match, which is crude; the point is the ratio.

**Correction: ZoomInfo has a topic filter, and it works.** The first version of this section said ZoomInfo had no topic filter tied to the seller. It has one: Scoop topics (from `lookup` with `scoop-topics`), such as 178 Logistics / Supply Chain, 102 Automation and 321 Warehouse Operations. Measured at 10 accounts, last 90 days, same day:

| | Scoops read | Job postings | Matching the seller's keywords |
|---|---|---|---|
| Unfiltered (first 100 per account) | 766 | 177 (23%) | 93 (12%) |
| Topic-filtered (178, 102, 321) | 71 | 0 | 54 (76%) |

- Reading the 50 topic-filtered Scoops at 8 accounts by hand, 13 were clearly about the seller's space (for example Procter & Gamble's Intelligent Distribution Center program, PepsiCo's 470,000 sq ft warehouse fit-out), 16 were related, and 21 were noise. The noise was mostly trade-show listings tagged "Warehouse Operations", plus the same story repeated (one sustainability item appeared 3 times).
- **So the gap is in the defaults, not the data.** The filter isn't applied by the tool an agent naturally calls per account (`enrich_company_signals` returned 5 job postings in 10 Scoops), nothing maps a seller's context to topic IDs (this org's GTM context is empty), the REST API calls the filter `scoopTopic` while the MCP calls it `scoopTopics`, and MCP `search_scoops` can't filter by ZoomInfo company ID at all (only ticker), so private companies can't be targeted through the MCP.
- **Types don't say what happened.** Kimberly-Clark's completed acquisition of Kenvue is typed "Person-Based" because an executive is quoted, with topic "Acquisitions"; a filter on type "Mergers & Acquisitions" returned nothing for Kimberly-Clark. Home Depot's CEO change appears as about 8 separate Scoops.
- **Mirage now uses the topic filter** (`config/seller.json`, `scoop_topic_ids`: the three seller topics plus 225 Acquisitions and 34 Facilities Relocation/Expansion), reads topics as well as types, and falls back to the unfiltered feed when a company has no tagged Scoops. Before the change, Procter & Gamble's top Scoop in Mirage was an AI molecular-discovery tool and Home Depot's an AI materials-list builder; after it, both are about distribution and fulfillment. The live ranking is Procter & Gamble, Home Depot, Kimberly-Clark.
- Scoop rows give the type as `types[].type`, while the Scoop-type lookup calls the same value `name`. Mirage read `name` and, until this run, scored every live Scoop as "unknown type".

## Can an agent match the account? (free)

50 more supply-chain companies, searched by name only, as many CRMs hold them.

| Measure | Result |
|---|---|
| Intended company ranked first by name | 44 of 50 |
| Names that return more than one record with the exact same name | 30 of 50 |
| Results per name search (median) | 38 |
| Match score on any result | none |
| Consumer website that ZoomInfo doesn't store (domain lookup finds nothing) | 5 of 50 (Kroger, Albertsons, Williams-Sonoma, Columbia Sportswear, Ollie's), plus Fanatics in the book |

The name search usually gets it right, but an agent can't tell when it hasn't: there's no score, and most names have exact-name twins.

## Platform behavior

- **A new token logs out the old one.** Requesting a token for the same app revokes the previous token, and the next call gets 401 "Your session has expired". Two agents or workers sharing one app log each other out. Mirage now refreshes once on 401.
- **The MCP endpoint rejects the API app.** The same app's token gets 403 at `https://mcp.zoominfo.com/mcp`: "This application does not have the required scope to access the requested resource '/mcp'", without naming the scope.
- **Search filters are loose.** A company search for industry keyword "wholesale distribution" returned an insurance group, a gas utility and a renewables firm among its first 10.
- **Region filters overlap (REST, 2026-12-07).** `search_contacts` with a `country` list per region (supply chain VPs and directors at Kimberly-Clark, Unilever and P&G) returned 114 people from 9 free calls; 17 (15%) came back under both the EMEA and North America lists. Rows carry no country, so Mirage's Find audiences shows them as "EMEA + North America" (friction log entry 56).
- **Name search is accent-sensitive (REST, 2026-12-07).** "Nestle" returned 25 subsidiaries without the parent; "Nestlé" put nestle.com (Vevey, 271,000 employees) first. Three of the unaccented results had letters missing from the name (friction log entry 57).

## The MCP server (assistant connector, hands-on)

Tested through ZoomInfo's connector in an AI assistant's connector directory (`https://mcp.zoominfo.com/mcp`, user sign-in), on the Kimberly-Clark account Mirage ranks second, so each MCP answer can be checked against what the REST API returned the same day. About 12 tool calls. 1 data credit and 11 AI credits.

| Tool | What it did | What it costs and returns |
|---|---|---|
| `get_gtm_context` | Returned this org's seller context: empty (no offerings, ICPs, personas or competitors). | Free. The output tells the model the context "MUST be maintained in the context window" and contains the signed-in user's login email. |
| `search_companies` "Walmart", US | 98 results. Two records named exactly "Walmart" (one is walmartmedia.com) and "Walmart DC 7015" as its own company. | Free. No match score and no parent field. Helpful `fieldResolution` metadata shows how each input was read. |
| `search_contacts` at Kimberly-Clark, `underManagement: true` | Worked as a label: rows carry `managementStatus.purchaseDate`, and it showed a senior leader this org enriched earlier through REST, though `hasEmail` is false for that person. | Free. The REST API accepts the same filter and ignores it (19,888 of 19,889 rows came back). The two surfaces disagree. |
| `enrich_contacts`, 2 people (1 already held, 1 new) | Returned `employmentHistory` with from and to dates and the previous employer's company ID. One senior leader's history shows a move into Kimberly-Clark from another consumer-goods company in January 2026. The email came back at kcc.com. | 1 data credit, read from the REST balance (1,005 → 1,004). The response has no cost or usage field; it has `retryInfo`. |
| `enrich_company_signals`, Kimberly-Clark | 20 signals: 10 of 908 news items, 10 of 49 Scoops, 0 intent. 5 of the 10 Scoops were job postings and the news included consumer press releases. One Scoop (2026-12-01) said the company is applying AI across procurement, supply planning and distribution, which is the seller's exact pitch. Another (2026-12-01) covered the merger with Kenvue; two news items (2026-11-25 and 12-03) named the Chief Supply Chain Officer. | 0 data credits (company already held). About 4–5k tokens for one company. `website` came back empty. |
| `get_recommended_contacts`, Kimberly-Clark | Ranks 4 and 5 were a Hadoop architect and an analytics scientist. Explanations cite reference people from `AMPLITUDE_EXPORTED`, `COPIED` and `VIEWED` contacts in hospitals, government and consulting. Some IDs are negative. | Free. No names, and nothing ties the picks to what the seller sells. |
| `lookup` intent topics | "found 0 total items". | Free. Doesn't say the free plan excludes intent. |
| `account_research`, Kimberly-Clark, "last 90 days, supply chain" | A written brief. It cited 2024 and April 2025 filings for a 90-day question; said "No M&A risk detected", against ZoomInfo's own Kenvue merger Scoop; said there is no dedicated Chief Supply Chain Officer, against ZoomInfo's own news naming one; gave a hire's date as "not specified" though the news item has it (2026-11-19); and left out the AI-in-supply-chain Scoop. | AI credits; the response doesn't say how many. GTM Studio's balance shows 11 AI credits used, and this was the only AI tool called. |
| `submit_feedback`, DATA_QUALITY (with the user's approval) | Reported kcc.com missing from Kimberly-Clark's `domainList`, with company ID 80970479 written into the text. | Free. The schema takes a category and free text only. The reply was a `createdAt` timestamp: no ticket ID, no status, nothing tying it to the record. |

**What the schemas show.** `search_contacts` lists about 60 parameters marked "deprecated… no longer actively supported", including the freshness filters (`validDateAfter`, `lastUpdatedDateAfter`) and the parent-company filters (`parentId`, `ultimateParentId`). Every agent loads them on every turn. MCP `enrich_contacts` has no `personHasMoved` or `noticeProvidedDate`, which REST has, and REST has no `employmentHistory`, which MCP has. No tool schema mentions cost.

**What the usage page shows.** GTM Studio's Usage page lists two rows for the day: "Enterprise API Person Enrich, 85" (84 through REST plus 1 through the MCP) and "Enterprise API Company Enrich, 11". MCP and API charges share one line, with no split by surface, app, agent or tool. The AI balance shows 11 used while the page's "Total AI credits used" tile shows 0 and no AI row appears; a banner says usage data lags the balance.

**What it means for Mirage's workflow.**
- **Job changes.** The MCP has the data Mirage's REST run couldn't get: a dated move with the previous employer. It costs a paid enrich per person, after the fact. A rep still can't ask "who moved into or out of my 12 accounts this month?" in one call.
- **Signals.** The single most useful signal of the whole evaluation (Kimberly-Clark applying AI to supply planning) arrived in a 20-item bundle that was half job postings and press releases, and ZoomInfo's own research tool then missed it.
- **Trust.** The AI research tool contradicted three facts in ZoomInfo's own data on the same account. An agent that passes this brief to a rep spreads the errors, and nothing in the response flags which claims are backed by which record.
- **Seller context.** Recommendations and research use no seller context because the org has none, and nothing prompts the user to add it. Mirage carries its own seller profile (`config/seller.json`) for that reason.

## Do ZoomInfo's AI research tools agree with ZoomInfo's own data? (5 briefs)

Each brief got the same request: a supply chain automation seller preparing a Monday account review asks what changed in the last 90 days, with a date for each fact. Every claim was checked against ZoomInfo's own Scoops for the same company and window (free `search_scoops`).

| Brief | What ZoomInfo's own Scoops held | What the brief said |
|---|---|---|
| Kimberly-Clark (account) | Kenvue acquisition completed (Nov 2026); a named Chief Supply Chain Officer (news 2026-11-25); AI across procurement and supply planning (2026-12-01) | "No M&A risk detected"; no dedicated Chief Supply Chain Officer; missed the AI Scoop; cited 2024–2025 filings |
| Procter & Gamble (account) | 18 topic-filtered Scoops, including the Supply 3.0 program, an Intelligent Distribution Center program and 15+ sites of unattended operations | "Insufficient data for 90-day window"; "no warehouse/automation/inventory planning initiatives captured"; suggested pulling "Q3 2024 onwards" earnings |
| Home Depot (account) | CEO change announced 2026-11-17, effective 2026-11-23; express delivery launch (2026-12-01); stores as fulfillment hubs | CEO change correct but "date not specified"; "no M&A, partnerships, or automation initiatives"; two different executives linked to the same profile |
| Border States (account, mid-market) | Agreement to acquire Interstate Electrical Supply (2026-11-18); a new EVP of strategy effective 2026-10-01; SAP-heavy hiring surge (2026-10-10) | "No recent M&A activity detected"; the EVP's date "not specified"; listed 2024 and 2025 moves as last-90-day changes and called it a good time to reach out |
| Kimberly-Clark's Chief Supply Chain Officer (contact) | Named in a 2026-11-25 Scoop | Confirmed the role that the account brief said didn't exist; gave tenure as "2 years 4 months" for a 2022 start (more than 4 years); "no recent news" |

- **5 of 5 briefs missed or contradicted facts that ZoomInfo's own data held for the same company and window.** 4 of 5 gave a date as "not specified" or computed it from a stale as-of date, though the Scoop carried the date.
- The briefs read as if they were written from an older profile snapshot, not from the live Scoops. The two research tools also disagree with each other on the same account.
- Claims of absence ("no M&A", "no initiatives") are the most dangerous output: a rep acts on them, and they are exactly the claims a check against the account's own Scoops would catch.
- **Cost:** about 10–11 AI credits per brief (42 for the last four, read from GTM Studio). A 12-account weekly review would use about 130 AI credits a week, so the free tier's 1,000 lasts under two months. No response states its cost.
- Sample: 5 briefs, one prompt. That is enough to show a pattern, not to give an error rate.

**Does filling in the seller's context fix it?** ZoomInfo's `get_gtm_context` describes the seller context as what makes the other tools relevant. This org's context was empty, so on 2026-12-06 (with the user's approval) it was filled through `update_gtm_context` with Meridian's company overview, one offering, three buyer personas (supply chain leader, Chief Supply Chain Officer or COO, CIO), two ICPs and three competitors. `get_gtm_context` confirmed all of it was saved. The write tool's own reply said only "Retrieved tenant settings", and "&" came back as "&amp;". Then the same three tools ran again on Kimberly-Clark:

| Tool | Before (empty context) | After (Meridian's context) |
|---|---|---|
| `get_recommended_contacts` | Ranks 4–5 a Hadoop architect and an analytics scientist; reference people from hospitals, government and consulting | Same reference people. Rank 1 a CFO; ranks 4–7 a Hadoop architect, an analytics scientist and two healthcare roles; the one supply chain VP at rank 10 |
| `enrich_company_signals` (Scoops) | 5 of 10 Scoops were job postings | 12 of 30 were job postings; the completed Kenvue acquisition wasn't among them; selection didn't follow the offering or ICPs |
| `account_research`, same request | Cited 2024–2025 filings; "no M&A risk"; no Chief Supply Chain Officer | Under "Key changes (last 90 days)" it listed a 2024 transformation program, 2024 divestitures and a March 2025 10-Q. It said there were "no public announcements" on supply chain initiatives (ZoomInfo has the 2026-12-01 Scoop). It missed the $35–40M spot-freight cost Scoop (2026-11-11), the most useful opening for this seller, and called a new Chief Customer Officer a likely supply chain buyer |

- **Filling the context didn't change what the tools returned.** Recommendations used the same reference people, signals weren't filtered by the offering or ICPs, and research still treated old filings as recent. The gap is in the tools; a customer who completes setup gets the same results.
- Cost: 12 AI credits for the context write and one brief together (947 → 935).
- One account, one before-and-after. It isolates the context as the only change.

## Lookalikes and change alerts

**Find Similar Companies** (MCP, free) returns a similarity score, which search doesn't.
- For Border States (same size, US) the top 5 were true peers (electrical distributors). After rank 5 it drifted into electric utilities (Basin Electric, NYSEG, MDU Resources), which seem to match on the word "Electric" and the region. All the distributors are coded "Home Improvement & Hardware Retail", though they sell business to business.
- For Kimberly-Clark it returned Kenvue at rank 17 (now part of Kimberly-Clark), two separate Koch records, a 50-person consulting firm at rank 25, and three accounts already in the seller's book. There is no way to exclude companies the seller already owns or the company's own subsidiaries.

**Change alerts (from ZoomInfo's docs, not tested).** ZoomInfo documents webhooks for record updates through the Monitoring API ([Webhooks and Events](https://docs.zoominfo.com/docs/webhooks-and-events); [apis.io summary](https://apis.io/apis/zoominfo/zoominfo-monitoring-api-webhooks-api/); [Hookdeck guide](https://hookdeck.com/webhooks/platforms/guide-to-zoominfo-webhooks-features-and-best-practices)). Per those sources:
- They need Scaling API or Monitoring entitlement, and cover only records the customer has enriched in the last 12 months.
- "Update" is the only event; a job change arrives as an ordinary record update, with no dedicated job-change event.
- Payloads can carry only the changed attributes, and requests aren't signed.

They aren't reachable from the MCP. When fetched on 2026-12-06, the docs.zoominfo.com links redirected to docs.gtm.ai pages that returned 404. For Mirage's workflow this covers "a champion I already paid for moved". It doesn't cover "a new supply chain leader joined my account", which needs search.


## One decision call compared with today's tools (Agent Hub, 8 December)

The Agent Hub's decision service builds each answer from the same free calls an agent makes today (company match, Scoops, new leaders, recommended contacts, committee search), then returns one object. Measured live on 2026-12-08, free calls only:

| Company (domain given) | Calls | Rows returned | Raw response size | Decision size | Verdict |
|---|---|---|---|---|---|
| Kimberly-Clark | 9 | 211 | 150 KB (about 38,000 tokens) | 3.5 KB | Act now, high confidence |
| Reckitt | 8 | 187 | 131 KB | 2.9 KB | Watch (one kind of signal: three Scoops) |
| Nike | 8 | 212 | 149 KB | 2.6 KB | Watch |

By name alone, "Kimberly-Clark" matched more than one record and the decision stopped at "Pick a company first" with no credits spent. With the domain it resolved.

The recorded demo run later the same day gave: Kimberly-Clark with its domain, 9 calls, 211 rows, 150 KB raw, a 3.2 KB decision, act now with high confidence. Walmart with no domain (as in the CRM): 2 calls, then "Pick a company first" with two Bentonville records (2,100,000 and 513 employees). After picking the larger one by company ID: 10 calls, 257 rows, 171 KB raw, a 3.4 KB decision, act now with high confidence.

## The prospecting agent under policies (Agent Hub, 8 December)

The prospecting agent searched supply chain and operations VPs and directors at Kimberly-Clark (a named account), Reckitt and Henkel, in North America and EMEA, with a daily budget of 4 credits. Live, n = 12 people:

- 4 Kimberly-Clark people: held by the named-account policy and routed to the account owner.
- 4 Reckitt people verified (4 credits). 3 passed every policy. 1 was blocked because enrichment conflicted with the company record, and the conflict became a correction.
- 4 Henkel people: held when the 4-credit budget was spent.
- 13 ZoomInfo calls. The balance went from 968 to 964.

In the recorded demo run, the account review agent ran first in the same hub, so the collision rule also fired: the prospecting agent's email to a Kimberly-Clark champion was blocked because the account review agent had emailed that person the same morning. The other results matched (3 Kimberly-Clark people held, 1 Reckitt email blocked after a conflict, 4 Henkel verifications held by the budget). Across all three agents: 31 proposed actions, 18 allowed, 11 held, 2 blocked, 13 credits.
