"""Masking for contact details. Raw emails and phones never leave the enrich step."""

# In live mode the people are real, so the screen shows first name and last initial. The server sets this per run.
SHORT_NAMES = False


def person_name(first: str, last: str) -> str:
    if SHORT_NAMES and last:
        return f"{first} {last[:1]}.".strip()
    return f"{first} {last}".strip()


def mask_email(email: str) -> str:
    if not email or "@" not in email:
        return ""
    local, domain = email.split("@", 1)
    return f"{local[:1]}•••@{domain}"


def mask_phone(phone: str) -> str:
    digits = [c for c in phone or "" if c.isdigit()]
    if len(digits) < 4:
        return ""
    return "•••-•••-" + "".join(digits[-4:])


def email_domain(email: str) -> str:
    return email.split("@", 1)[1].lower() if email and "@" in email else ""
