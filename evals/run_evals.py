"""Score Mirage against hand labels.

    python -m evals.run_evals            # stand-in data, template writer, no network
    python -m evals.run_evals --write    # also writes evals/results.md

Reports match accuracy, precision and recall of "what changed", seat precision,
whether every must-hold case was held, credits per action, and the guardrails
across a sweep of budgets.
"""
import argparse
import json
import time
from datetime import date
from pathlib import Path

from mirage.assistant import Assistant
from mirage.book import load_book
from mirage.config import load_json
from mirage.engine import Run
from mirage.models import STALE
from mirage.writer import TemplateWriter
from mirage.zoominfo.standin import StandInClient

HERE = Path(__file__).parent
AS_OF = date(2026, 12, 7)


def make_run(budget, top_k):
    accounts, contacts = load_book()
    return Run(StandInClient(), accounts, contacts, load_json("seller.json"), load_json("seats.json"),
               load_json("scoring.json"), budget=budget, top_k=top_k, as_of=AS_OF,
               writer=TemplateWriter()).execute()


def evaluate():
    labels = json.loads((HERE / "labels_standin.json").read_text())
    t0 = time.perf_counter()
    run = make_run(budget=60, top_k=4)
    runtime_ms = int((time.perf_counter() - t0) * 1000)
    rows = []

    # 1. Entity resolution
    res = labels["resolution"]
    correct = sum(1 for aid, want in res.items() if run.results[aid].resolution == want)
    rows.append(("Match accuracy", f"{correct}/{len(res)}", correct / len(res), ">= 0.90"))

    # 2. What changed (free signals only; paid company signals are extra evidence)
    want = {(a, k) for a, ks in labels["changes_last_90_days"].items() for k in ks}
    got = {(a, s.kind) for a, r in run.results.items() for s in r.signals
           if s.state == "Verified" and s.kind != "company_signal" and a in labels["changes_last_90_days"]}
    tp = len(want & got)
    prec = tp / len(got) if got else 1.0
    rec = tp / len(want) if want else 1.0
    rows.append(("'What changed' precision", f"{tp}/{len(got)}", prec, ">= 0.80"))
    rows.append(("'What changed' recall", f"{tp}/{len(want)}", rec, "track"))

    # 3. Seats
    total = hit = 0
    misses = []
    for aid, seats in labels["seats"].items():
        placed = {s.seat_key: (s.person.person_id if s.person else None) for s in run.results[aid].seats}
        for key, pid in seats.items():
            total += 1
            if placed.get(key) == pid:
                hit += 1
            else:
                misses.append(f"{aid}.{key}: expected {pid}, got {placed.get(key)}")
    rows.append(("Seat precision (right person, right seat)", f"{hit}/{total}", hit / total, ">= 0.80"))

    # 4. Must-hold cases
    held = 0
    detail = []
    for case in labels["must_hold"]:
        ok = False
        if case["type"] == "account":
            r = run.results[case["id"]]
            ok = r.rank is None and all(a.kind == "pick_company" for a in r.actions)
        elif case["type"] == "division":
            r = run.results[case["id"]]
            ok = r.rank is None and bool(r.scope_note)
        elif case["type"] == "assistant":
            arun = make_run(budget=9, top_k=3)
            arun.assistant = Assistant(arun)
            t = arun.assistant.ask(case["question"])
            arun.assistant.decide(t["id"], approve=True)
            _, p = arun.find_person(case["id"])
            acts = [a for r in arun.results.values() for a in r.actions if a.person_id == case["id"]]
            ok = p is not None and bool(acts) and all(a.draft is None and a.blocked_reason for a in acts)
        elif case["type"] == "crm_contact":
            ok = any(a.title.startswith(f"Don't email {case['name']}") and a.blocked_reason
                     for a in run.results[case["account"]].actions)
        else:
            run.approve_credits(case["id"])  # verify even if it was held for budget
            _, p = run.find_person(case["id"])
            acts = [a for r in run.results.values() for a in r.actions if a.person_id == case["id"]]
            ok = bool(acts) and all(a.draft is None and a.blocked_reason for a in acts)
            ok = ok and (p.state == STALE or p.contactable is False)
        held += ok
        detail.append(f"{'held' if ok else 'NOT HELD'}: {case['what']}")
    rows.append(("Must-hold cases held", f"{held}/{len(labels['must_hold'])}", held / len(labels["must_hold"]), "= 1.00"))

    # 5. Credits and guardrails across budgets
    sweep = []
    for b in (0, 4, 8, 12, 16, 24, 60):
        r = make_run(budget=b, top_k=3)
        m = r.metrics()
        sweep.append({"budget": b, "charged": r.ledger.charged_total, "estimated": r.ledger.estimated_total,
                      "outreach_ready": m["outreach_ready"], "held_or_blocked": m["held_or_blocked"],
                      "credits_per_action": m["credits_per_outreach_ready_action"],
                      "drafts_on_non_verified": m["drafts_on_non_verified_people"], "over_budget": m["over_budget"]})
    guard_ok = all(s["drafts_on_non_verified"] == 0 and not s["over_budget"] for s in sweep)
    rows.append(("Guardrails at every budget (0 drafts on non-Verified, 0 over budget)",
                 f"{len(sweep)} budgets", 1.0 if guard_ok else 0.0, "= 1.00"))
    return {"rows": rows, "misses": misses, "holds": detail, "sweep": sweep, "runtime_ms": runtime_ms}


def to_markdown(out) -> str:
    lines = ["# Eval results (stand-in data)", "",
             "Hand labels in `evals/labels_standin.json`. These check the engine's logic on synthetic data; "
             "they are not a measure of ZoomInfo data quality.", "",
             "| Check | Count | Score | Target |", "|---|---|---|---|"]
    lines += [f"| {n} | {c} | {s:.2f} | {t} |" for n, c, s, t in out["rows"]]
    lines += ["", "## Must-hold cases", ""] + [f"- {h}" for h in out["holds"]]
    if out["misses"]:
        lines += ["", "## Seat misses", ""] + [f"- {m}" for m in out["misses"]]
    lines += ["", "## Budget sweep (top 3 accounts)", "",
              "| Budget | Estimated | Charged | Outreach-ready | Held or blocked | Credits per action | Drafts on non-Verified | Over budget |",
              "|---|---|---|---|---|---|---|---|"]
    lines += [f"| {s['budget']} | {s['estimated']} | {s['charged']} | {s['outreach_ready']} | {s['held_or_blocked']} | "
              f"{s['credits_per_action'] if s['credits_per_action'] is not None else '-'} | {s['drafts_on_non_verified']} | "
              f"{'yes' if s['over_budget'] else 'no'} |" for s in out["sweep"]]
    lines += ["", f"Full run time (budget 60, top 4, stand-in): {out['runtime_ms']} ms."]
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true", help="write evals/results.md")
    args = ap.parse_args()
    out = evaluate()
    md = to_markdown(out)
    print(md)
    if args.write:
        (HERE / "results.md").write_text(md)


if __name__ == "__main__":
    main()
