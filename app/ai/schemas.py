from typing import Literal

from pydantic import BaseModel, Field

# Must match the knowledge_base/*.md file names (plus "other").
Section = Literal[
    "products", "setup-and-troubleshooting", "app-and-subscription",
    "returns-and-warranty", "shipping", "other",
]


class Classification(BaseModel):
    section: Section
    language: str = Field(description="Language of the latest customer message, e.g. English")
    needs_human: bool = Field(description="True when an always-escalate rule applies")
    reason: str = Field(description="One sentence explaining the classification")
    acknowledgement: str = Field(
        description="Short note to the customer, in their language, that a colleague replies"
    )


class Issue(BaseModel):
    product: Literal["headband", "app"]
    model: str | None = Field(
        default=None, description="Muse model, e.g. Muse S Athena, Muse 2, Muse S (Gen 2)"
    )
    problem: Literal[
        "wont-pair", "wont-charge", "poor-signal", "app-problem",
        "physical-damage", "missing-item",
    ]
    order_number: str | None = None
    days_since_delivery: int | None = None
    troubleshooting_done: bool = Field(
        default=False,
        description="True when the customer already tried the troubleshooting steps for this problem",
    )


class AgentReply(BaseModel):
    action: Literal["reply", "escalate"]
    reply: str = Field(description="The email to the customer, plain text")
    reasoning: str = Field(description="Which knowledge base entries you used, and why")
    enough_information: bool = Field(description="True when the knowledge base answers the question")
    promises_an_action: bool = Field(
        description="True when the reply promises a refund, return label, replacement, shipment, date, or call"
    )
    issue: Issue | None = Field(
        default=None, description="Fill in when the customer reports a problem with a headband or the app"
    )


class Decision(BaseModel):
    action: Literal["reply", "escalate"]
    section: str
    reply: str
    reason: str
    proposed_action: str | None = None
