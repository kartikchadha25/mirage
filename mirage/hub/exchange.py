"""Bet 4, the buyer exchange: buyers' agents post what they need, opted in and anonymous; ZoomInfo matches
sellers, and the seller's agent answers inside the exchange. Fully simulated, with made-up buyers.
"""
import json
from datetime import date, timedelta
from typing import Dict, List

from ..config import DATA_DIR


def load_requests(as_of: date) -> List[Dict]:
    raw = json.loads((DATA_DIR / "exchange.json").read_text())["requests"]
    out = []
    for r in raw:
        r = dict(r)
        r["posted"] = (as_of + timedelta(days=int(r["posted"]))).isoformat()
        r["respond_by"] = (as_of + timedelta(days=int(r["respond_by"]))).isoformat()
        r["status"] = "New"
        r["response"] = None
        r["revealed"] = None
        out.append(r)
    return out


def match(request: Dict, seller: Dict) -> Dict:
    words = [k.lower() for k in seller.get("relevance_keywords", [])] + seller["product"].lower().split(", ")
    text = (request["need"] + " " + " ".join(request["topics"])).lower()
    hits = sorted({k for k in words if k and k in text})
    score = min(100, 25 * len(hits))
    fit = "Strong fit" if score >= 50 else ("Possible fit" if score >= 25 else "Not a fit")
    return {"score": score, "fit": fit, "matched_on": hits[:5]}


def draft_response(request: Dict, seller: Dict) -> str:
    topics = ", ".join(match(request, seller)["matched_on"][:3]) or "your request"
    return (f"Thanks for posting this. {seller['company']} works on {topics}: we plan inventory, route orders "
            f"across warehouses and automate distribution center work. We can share two reference projects of a "
            f"similar size and a fixed-scope pilot plan that fits your timeline. We'll keep the conversation inside "
            f"the exchange until you choose to share your details.")
