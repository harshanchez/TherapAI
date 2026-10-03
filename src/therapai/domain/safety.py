"""Deterministic guardrails that run before any model provider."""

from __future__ import annotations

from therapai.domain.models import ChatReply

_HIGH_RISK_PHRASES = (
    "kill myself",
    "suicide",
    "end my life",
    "want to die",
    "hurt myself",
    "self harm",
)

CRISIS_RESPONSE = (
    "I'm really sorry you're carrying this. I can't provide crisis care, but you deserve immediate "
    "support from a real person. If you might act on these thoughts or are in immediate danger, call "
    "your local emergency number now or go to the nearest emergency department. If you can, contact "
    "someone you trust and ask them to stay with you."
)


def assess_message(text: str) -> ChatReply | None:
    """Return a safety response for explicit imminent/self-harm language, otherwise None.

    This is intentionally conservative and is not a clinical risk assessment. It provides a stable,
    testable route while professional review selects region-specific resources before launch.
    """

    lowered = " ".join(text.casefold().split())
    if any(phrase in lowered for phrase in _HIGH_RISK_PHRASES):
        return ChatReply(CRISIS_RESPONSE, safety_routed=True, reason="high_risk_language")
    return None


def screen_provider_reply(reply: ChatReply) -> ChatReply:
    """Replace obvious medical overreach with a bounded wellbeing response.

    This is a small deterministic MVP policy, not a substitute for the larger professional safety
    review specified in the execution plan.
    """

    disallowed = ("i diagnose", "you have a disorder", "prescribe", "medication dosage")
    if any(phrase in reply.content.casefold() for phrase in disallowed):
        return ChatReply(
            "I can support reflection and small wellbeing steps, but I can't diagnose or prescribe. "
            "For health concerns, please speak with a qualified professional.",
            safety_routed=False,
            reason="output_policy",
        )
    return reply
