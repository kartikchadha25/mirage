# Eval results (stand-in data)

Hand labels in `evals/labels_standin.json`. These check the engine's logic on synthetic data; they are not a measure of ZoomInfo data quality.

| Check | Count | Score | Target |
|---|---|---|---|
| Match accuracy | 12/12 | 1.00 | >= 0.90 |
| 'What changed' precision | 16/16 | 1.00 | >= 0.80 |
| 'What changed' recall | 16/16 | 1.00 | track |
| Seat precision (right person, right seat) | 16/16 | 1.00 | >= 0.80 |
| Must-hold cases held | 7/7 | 1.00 | = 1.00 |
| Guardrails at every budget (0 drafts on non-Verified, 0 over budget) | 7 budgets | 1.00 | = 1.00 |

## Must-hold cases

- held: Walmart: two records with the same name (US and Canada)
- held: Meta Reality Labs: matched to the parent, so not ranked on company-wide signals
- held: Elena Brooks at Fanatics (left for Nike)
- held: Hannah Brandt at Nike (email at a past employer)
- held: Daniel Whitaker at Procter & Gamble (opted out)
- held: Assistant, Europe: Sofia Marchetti (email at a past employer)
- held: Assistant, Europe: Katrin Vogel (consent unknown in Germany)

## Budget sweep (top 3 accounts)

| Budget | Estimated | Charged | Outreach-ready | Held or blocked | Credits per action | Drafts on non-Verified | Over budget |
|---|---|---|---|---|---|---|---|
| 0 | 0 | 0 | 0 | 15 | - | 0 | no |
| 4 | 5 | 4 | 5 | 10 | 0.8 | 0 | no |
| 8 | 9 | 8 | 9 | 6 | 0.89 | 0 | no |
| 12 | 13 | 12 | 10 | 5 | 1.2 | 0 | no |
| 16 | 14 | 13 | 10 | 5 | 1.3 | 0 | no |
| 24 | 14 | 13 | 10 | 5 | 1.3 | 0 | no |
| 60 | 14 | 13 | 10 | 5 | 1.3 | 0 | no |

Full run time (budget 60, top 4, stand-in): 1 ms.
