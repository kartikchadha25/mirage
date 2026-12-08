"""Reads the rep's book: the CSV files that stand in for the CRM."""
import csv
from pathlib import Path
from typing import List, Tuple

from .config import DATA_DIR
from .models import BookAccount, BookContact


def load_book(folder: Path = DATA_DIR / "standin") -> Tuple[List[BookAccount], List[BookContact]]:
    with open(folder / "accounts.csv", newline="") as f:
        accounts = [BookAccount(r["account_id"], r["name"], r.get("domain", "").strip(),
                                r.get("owner", ""), r.get("last_touch", ""),
                                (r.get("email_domains") or "").strip()) for r in csv.DictReader(f)]
    contacts: List[BookContact] = []
    path = folder / "contacts.csv"
    if path.exists():
        with open(path, newline="") as f:
            contacts = [BookContact(r["account_id"], r["first_name"], r["last_name"],
                                    r.get("title", ""), r.get("crm_role", "").strip())
                        for r in csv.DictReader(f)]
    return accounts, contacts
