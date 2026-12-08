"""Writers turn evidence into a short "why now" and drafts. They never rank or decide.

ClaudeWriter uses Claude with a JSON schema and must cite evidence IDs it was given.
TemplateWriter is the offline fallback (no API key, a refusal, or an error).
Both outputs pass through validate(), which drops any draft that cites evidence it
wasn't given or names a person who isn't Verified.

Claude sees first names, titles, seats and signal summaries only: never emails or phones.
"""
import json
from typing import Dict, List

from .models import AccountResult, Draft, Person, Signal

MODEL = "claude-opus-5-5"

SYSTEM = """You write for an account executive who sells {product}.
You get one account, a list of evidence items (each with an id), and the people the rep may contact.

Write:
1. why_now: two sentences on why this account deserves attention this week, using only the evidence.
2. One short email draft per person: a subject and a body under 110 words, written for that person's seat.

Rules:
- Use only facts in the evidence list. Don't invent numbers, names, products or events.
- List the ids of the evidence each piece relies on. Every draft must cite at least one id.
- Never mention intent data, buyer research, or that you saw someone researching a topic. Refer to public events (funding, hires, announcements) instead, or speak to the problem in general.
- Plain, specific language. No hype, no "I hope this finds you well".
- Sign drafts as "[Rep name]"."""

SCHEMA = {
    "type": "object",
    "properties": {
        "why_now": {"type": "string"},
        "why_now_evidence_ids": {"type": "array", "items": {"type": "string"}},
        "drafts": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "person_id": {"type": "string"},
                    "subject": {"type": "string"},
                    "body": {"type": "string"},
                    "evidence_ids": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["person_id", "subject", "body", "evidence_ids"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["why_now", "why_now_evidence_ids", "drafts"],
    "additionalProperties": False,
}


def _payload(seller: Dict, r: AccountResult, evidence: List[Signal], people: List[Person], seat_of: Dict) -> Dict:
    return {
        "account": r.account.name,
        "evidence": [{"id": s.signal_id, "summary": s.summary, "date": s.date} for s in evidence],
        "people": [{"person_id": p.person_id, "first_name": p.first_name, "title": p.title,
                    "company": p.company_name or r.account.name,
                    "seat": seat_of.get(p.person_id) or (f"Worked with the rep at {p.previous_company}; now at a new company"
                                                         if p.previous_company else "Found by the assistant; no committee seat")}
                   for p in people],
    }


def validate(raw: Dict, evidence: List[Signal], people: List[Person], writer: str) -> Dict:
    ids = {s.signal_id for s in evidence}
    allowed = {p.person_id for p in people}
    notes, drafts = [], []
    for d in raw.get("drafts", []):
        cited = [e for e in d.get("evidence_ids", []) if e in ids]
        bad = [e for e in d.get("evidence_ids", []) if e not in ids]
        if d.get("person_id") not in allowed:
            notes.append(f"dropped a draft for a person who isn't cleared ({d.get('person_id')})")
            continue
        if not cited or bad:
            notes.append(f"dropped a draft for {d['person_id']}: cited unknown or no evidence {bad or ''}".strip())
            continue
        drafts.append(Draft(d["person_id"], d["subject"].strip(), d["body"].strip(), cited, writer))
    why_ids = [e for e in raw.get("why_now_evidence_ids", []) if e in ids]
    why = raw.get("why_now", "").strip()
    if why and not why_ids:
        notes.append("'why now' cited no known evidence; replaced with the evidence list")
        why = "; ".join(s.summary for s in evidence[:3])
    return {"why_now": why, "drafts": drafts, "notes": notes, "writer": writer}


class TemplateWriter:
    name = "template"

    def write(self, seller: Dict, r: AccountResult, evidence: List[Signal], people: List[Person],
              seat_of: Dict, include_why_now: bool = True) -> Dict:
        ranked = sorted(evidence, key=lambda s: s.weight, reverse=True)
        why = "; ".join(s.summary for s in ranked[:3]) + "." if ranked else ""
        raw = {"why_now": why, "why_now_evidence_ids": [s.signal_id for s in ranked[:3]], "drafts": []}
        order = {"scoop": 0, "new_leader": 1, "company_signal": 2, "intent": 3}
        for p in people:
            former = bool(p.previous_company)  # a contact who moved here from another account
            if former:
                hook = next((s for s in evidence if s.kind in ("champion_left", "champion_joined")
                             and p.person_id in s.signal_id), None)
                opener = (f"Congratulations on the move to {p.company_name or r.account.name}. "
                          f"I enjoyed working with you at {p.previous_company}.")
            else:
                cands = sorted((s for s in evidence if s.kind in order), key=lambda s: (order[s.kind], -s.weight))
                hook = cands[0] if cands else None
                opener = self._opener(hook, p, r.account.name) if hook else ""
            if not hook:
                continue
            seat = seat_of.get(p.person_id, "")
            bridge = ("If automation is on your list there, I'd like to pick up where we left off. " if former else
                      "Teams in that position often find warehouse and order-routing work growing faster than headcount. ")
            body = (f"Hi {p.first_name},\n\n{opener} "
                    f"{bridge}"
                    f"{seller['company']} automates inventory planning, order routing across warehouses and "
                    f"distribution center tasks, {self._seat_line(seat)}.\n\n"
                    f"Worth a 20-minute call next week?\n\n[Rep name]")
            company = (p.company_name or r.account.name) if former else r.account.name
            raw["drafts"].append({"person_id": p.person_id, "subject": f"{company} and supply chain automation",
                                  "body": body, "evidence_ids": [hook.signal_id]})
        return validate(raw, evidence, people, self.name)

    @staticmethod
    def _opener(hook: Signal, p: Person, company: str) -> str:
        if hook.kind == "scoop":
            desc = hook.summary.split(": ", 1)[-1]
            return f"I saw that {company} {desc[0].lower() + desc[1:]}."
        if hook.kind == "new_leader":
            if p.person_id in hook.signal_id:
                return "Congratulations on the new role."
            title = hook.summary.split(":", 1)[0].replace("New ", "")
            return f"I saw that {company} recently brought on a new {title}."
        if hook.kind == "champion_joined":
            return f"I saw that {company} recently brought on a new {hook.summary.split('joined as ', 1)[-1]}."
        if hook.kind == "company_signal":
            return f"One thing stood out about {company}: {hook.summary.split(': ', 1)[-1].lower()}."
        return "Supply chain automation is on a lot of agendas this quarter."  # never quote intent to a prospect

    @staticmethod
    def _seat_line(seat: str) -> str:
        return {
            "Champion": "and gives your operations team one place to run it",
            "Economic Buyer": "and shows the cost per order it saves",
            "Technical Evaluator": "and connects to the WMS and ERP you already run",
            "Security / Procurement": "and comes with a standard security review pack",
        }.get(seat, "and fits the systems your team already runs")


class ClaudeWriter:
    name = "claude"

    def __init__(self, api_key: str):
        import anthropic  # imported here so tests without the SDK configured still run
        self._anthropic = anthropic
        self.client = anthropic.Anthropic(api_key=api_key, max_retries=2, timeout=120.0)
        self.fallback = TemplateWriter()

    def write(self, seller: Dict, r: AccountResult, evidence: List[Signal], people: List[Person],
              seat_of: Dict, include_why_now: bool = True) -> Dict:
        if not evidence:
            return {"why_now": "", "drafts": [], "notes": ["no verified evidence; nothing written"], "writer": self.name}
        payload = _payload(seller, r, evidence, people, seat_of)
        try:
            resp = self.client.beta.messages.create(
                model=MODEL,
                max_tokens=16000,
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
                output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}},
                system=SYSTEM.format(product=seller["product"]),
                messages=[{"role": "user", "content": json.dumps(payload, indent=1)}],
            )
        except self._anthropic.AuthenticationError:
            return self._fallback(seller, r, evidence, people, seat_of, "AI key rejected")
        except self._anthropic.RateLimitError:
            return self._fallback(seller, r, evidence, people, seat_of, "AI model rate-limited")
        except self._anthropic.APIStatusError as e:
            return self._fallback(seller, r, evidence, people, seat_of, f"AI model API error {e.status_code}")
        except self._anthropic.APIConnectionError:
            return self._fallback(seller, r, evidence, people, seat_of, "AI model unreachable")
        if resp.stop_reason == "refusal":
            return self._fallback(seller, r, evidence, people, seat_of, "AI model declined")
        if resp.stop_reason == "max_tokens":
            return self._fallback(seller, r, evidence, people, seat_of, "AI model output cut off")
        text = next((b.text for b in resp.content if b.type == "text"), "")
        try:
            raw = json.loads(text)
        except json.JSONDecodeError:
            return self._fallback(seller, r, evidence, people, seat_of, "AI model returned invalid JSON")
        return validate(raw, evidence, people, self.name)

    def _fallback(self, seller, r, evidence, people, seat_of, why: str) -> Dict:
        out = self.fallback.write(seller, r, evidence, people, seat_of)
        out["notes"] = [f"{why}; used the template writer"] + out["notes"]
        return out


def make_writer(api_key: str):
    return ClaudeWriter(api_key) if api_key else TemplateWriter()
