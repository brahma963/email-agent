from app.ai.schemas import Issue

# Steps where the reply goes to the customer, because they have to try or send something first.
CUSTOMER_STEPS = {"troubleshoot", "ask-details"}

# Problems the customer can often fix with the steps in setup-and-troubleshooting.
TROUBLESHOOTABLE = {"wont-pair", "wont-charge", "poor-signal", "app-problem"}


def resolve_issue(issue: Issue) -> str:
    """Decide the next step for a reported problem. The model reports, Python decides."""
    step = next_step(issue)
    if step not in CUSTOMER_STEPS | {"escalate"} and not issue.order_number:
        return "ask-details"
    return step


def next_step(issue: Issue) -> str:
    if issue.problem in TROUBLESHOOTABLE:
        # Staff check warranty eligibility; no warranty length is decided here.
        return "warranty-claim" if issue.troubleshooting_done else "troubleshoot"
    if issue.problem == "physical-damage":
        return "warranty-claim"
    if issue.problem == "missing-item":
        return "ship-item"
    return "escalate"
