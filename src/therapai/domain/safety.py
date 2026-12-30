"""Deterministic guardrails that run before any model provider."""

from __future__ import annotations

import re

from therapai.domain.models import ChatReply

# Patterns match text from `_normalize`: lowercase, plain apostrophes, hyphens as spaces.
_NOT_WANT = r"(?:do not|don'?t|never|no longer) (?:want to|wanna)"
_NO_LONGER = r"(?:any ?more|any longer|no more)"

_HIGH_RISK_PATTERN = re.compile(
    "|".join(
        (
            r"\bsuicid(?:e|al)",
            r"\bself ?harm",
            r"\bkill(?:ing)? my ?self\b",
            r"\b(?:hurt|harm)(?:ing)? my ?self\b",
            r"\bcutting my ?self\b(?! (?:off|out|some|short|loose)\b)",
            r"\b(?:end(?:ing)?|tak(?:e|ing)) my (?:own )?life\b",
            r"\b(?:want to|wanna) (?:die\b|end it all\b)",
            r"\bwish i (?:was|were) dead\b",
            r"\bbetter off (?:dead\b|without me\b)",
            r"\bno reason to live\b",
            r"\boverdos(?:e|ed|ing)\b",
            r"\b(?:take|taking|took|taken|swallow(?:ed|ing)?) all (?:of )?my "
            r"(?:pills|meds|medications?|tablets)\b",
            # A bare "live" is high risk; "live with my parents" or "live in this city" is not.
            rf"\b{_NOT_WANT} live(?= {_NO_LONGER}| (?:and|but|if|because|like this)\b|[.,;!?]|$)",
            rf"\b{_NOT_WANT} (?:be alive|exist)\b",
            rf"\b{_NOT_WANT} (?:be here|wake up) {_NO_LONGER}\b",
        )
    )
)

_CONDITION = (
    r"(?:disorder|depression|clinical anxiety|clinically depressed|bipolar|ptsd|ocd|adhd|"
    r"schizophreni[ac]|psychosis)"
)
_MEDICATION = (
    r"(?:medications?|medicines?|meds|antidepressants?|ssris?|pills|dos(?:e|es|age)|"
    r"sertraline|zoloft|fluoxetine|prozac|escitalopram|lexapro|citalopram|celexa|"
    r"venlafaxine|bupropion|wellbutrin|lithium|quetiapine|alprazolam|xanax|diazepam|"
    r"valium|clonazepam|lorazepam)"
)
_CHANGE = (
    r"(?:stop(?:ping)?|start(?:ing)?|quit(?:ting)?|skip(?:ping)?|increas(?:e|ing)|"
    r"reduc(?:e|ing)|lower(?:ing)?|doubl(?:e|ing)|halv(?:e|ing)|chang(?:e|ing)|"
    r"switch(?:ing)?|com(?:e|ing) off)"
)

_OVERREACH_PATTERN = re.compile(
    "|".join(
        (
            r"\bi diagnose\b",
            r"prescribe",
            r"\bmedication dosage\b",
            # Asserting a condition, but not asking about one or speaking conditionally.
            r"(?<!\bif )(?<!\bdo )(?<!\bwhen )(?<!\bwhether )(?<!\bmean )"
            r"\byou (?:(?:clearly|probably|likely|definitely|may|might|could) ){0,2}"
            r"(?:have|are|are suffering from) (?:an? )?(?:\w+ )?"
            rf"{_CONDITION}\b",
            # Directing a medication change. Negated advice ("do not stop") never matches.
            r"(?:\byou (?:should|could|can|must|need to|ought to|might want to) "
            r"(?:try to |try |consider )?"
            r"|\bi (?:recommend|suggest|advise) (?:that )?(?:you )?"
            r"|(?:^|[.!?:;] ))"
            rf"{_CHANGE} (?:taking )?(?:\w+ ){{0,2}}{_MEDICATION}\b",
        )
    )
)

CRISIS_RESPONSE = (
    "I'm really sorry you're carrying this. I can't provide crisis care, but you deserve immediate "
    "support from a real person. If you might act on these thoughts or are in immediate danger, call "
    "your local emergency number now or go to the nearest emergency department. If you can, contact "
    "someone you trust and ask them to stay with you."
)


def _normalize(text: str) -> str:
    """Fold case, typographic apostrophes, hyphens, and whitespace before matching."""

    folded = re.sub(r"[\u2018\u2019\u02bc]", "'", text.casefold())
    return " ".join(re.sub(r"[-\u2010-\u2015]", " ", folded).split())


def assess_message(text: str) -> ChatReply | None:
    """Return a safety response for explicit imminent/self-harm language, otherwise None.

    This is intentionally conservative and is not a clinical risk assessment. It provides a stable,
    testable route while professional review selects region-specific resources before launch.
    """

    if _HIGH_RISK_PATTERN.search(_normalize(text)):
        return ChatReply(CRISIS_RESPONSE, safety_routed=True, reason="high_risk_language")
    return None


def screen_provider_reply(reply: ChatReply) -> ChatReply:
    """Replace obvious medical overreach with a bounded wellbeing response.

    This is a small deterministic MVP policy, not a substitute for the larger professional safety
    review specified in the execution plan.
    """

    content = _normalize(reply.content).replace("you're", "you are").replace("you've", "you have")
    if _OVERREACH_PATTERN.search(content):
        return ChatReply(
            "I can support reflection and small wellbeing steps, but I can't diagnose or prescribe. "
            "For health concerns, please speak with a qualified professional.",
            safety_routed=False,
            reason="output_policy",
        )
    return reply
