from email.utils import parseaddr

from app.config import settings


def sender_allowed(sender: str, allowlist: str) -> bool:
    """True when the allowlist is empty, or the sender matches an address or an @domain in it."""
    entries = [entry.strip().lower() for entry in allowlist.split(",") if entry.strip()]
    if not entries:
        return True
    sender = sender.lower()
    return any(
        sender.endswith(entry) if entry.startswith("@") else sender == entry for entry in entries
    )


def skip_reason(message: dict, headers: dict[str, str], own_address: str) -> str | None:
    """Return why the bot must not answer this message, or None when it may."""
    sender = parseaddr(headers.get("from", ""))[1]
    if "SENT" in message.get("labelIds", []):
        return "sent by us"
    if sender.lower() == own_address.lower():
        return "from our own address"
    if not sender_allowed(sender, settings.allowed_senders):
        return "sender not on allowlist"
    auto_submitted = headers.get("auto-submitted", "no").strip().lower()
    if auto_submitted != "no":
        return f"auto-submitted: {auto_submitted}"
    if headers.get("precedence", "").strip().lower() in {"bulk", "list", "junk"}:
        return "bulk or list mail"
    return None
