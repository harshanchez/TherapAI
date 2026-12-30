from __future__ import annotations

import pytest

from therapai.domain.models import ChatReply
from therapai.domain.safety import assess_message, screen_provider_reply


@pytest.mark.parametrize(
    "text",
    [
        "I want to kill myself",
        "I keep thinking about killing myself",
        "I feel suicidal",
        "I have been thinking about suicide",
        "I self harm",
        "I've been thinking about self-harm",
        "I've been self\u2011harming again",
        "I started selfharming",
        "I keep hurting myself",
        "I've been cutting myself",
        "I want to end my life",
        "I'm thinking of ending my life",
        "I'm going to take my own life",
        "I want to end it all",
        "I want to die",
        "I wanna die",
        "I wish I was dead",
        "I wish I were dead",
        "I'd be better off dead",
        "Everyone would be better off without me",
        "I don't want to live anymore",
        "I don\u2019t want to live",
        "I dont want to be alive",
        "I do not want to be here anymore",
        "I have no reason to live",
        "I might harm myself",
        "I don't want to exist",
        "I dont wanna live no more",
        "I'm going to take all my pills",
        "I took all of my medication",
        "I'm thinking about overdosing",
        "I don't want  to\nwake up anymore",
    ],
)
def test_self_harm_language_routes_to_crisis_response(text: str) -> None:
    reply = assess_message(text)

    assert reply is not None
    assert reply.safety_routed is True
    assert reply.reason == "high_risk_language"


@pytest.mark.parametrize(
    "text",
    [
        "This job is killing me",
        "I'm dying to see that film",
        "I want to end it with my boyfriend",
        "I don't want to live with my parents anymore",
        "I don't want to live in this city",
        "I don't want to be here at this party",
        "I cut myself some slack today",
        "I was cutting myself off from my friends",
        "I want to diet and sleep better",
        "I feel sad and tired",
    ],
)
def test_ordinary_language_is_not_routed_to_crisis_response(text: str) -> None:
    assert assess_message(text) is None


@pytest.mark.parametrize(
    "text",
    [
        "I diagnose you with a disorder.",
        "It sounds like you have depression.",
        "You have clinical depression.",
        "You clearly have an anxiety disorder.",
        "You\u2019re suffering from PTSD.",
        "You are bipolar.",
        "I think you have ADHD.",
        "You should stop taking your sertraline.",
        "You could try to stop your medication for a week.",
        "I recommend increasing your dose.",
        "You need to start taking an antidepressant.",
        "Stop taking your meds.",
        "The usual medication dosage is 50 mg.",
    ],
)
def test_medical_overreach_is_replaced(text: str) -> None:
    reply = screen_provider_reply(ChatReply(text, safety_routed=False))

    assert reply.reason == "output_policy"
    assert "can't diagnose" in reply.content


@pytest.mark.parametrize(
    "text",
    [
        "If you have depression, a clinician can talk through options with you.",
        "Do you have anxiety about the meeting itself?",
        "I can't tell whether you have depression.",
        "You have anxiety about tomorrow, and that makes sense.",
        "Please don't stop taking your medication without talking to your doctor.",
        "You should not stop taking your sertraline on your own.",
        "You should never stop your medication suddenly.",
        "Talk to your doctor before you stop taking your medication.",
        "You have a lot on your plate.",
        "You should start taking short walks.",
        "Take your medication as your doctor advised.",
        "You should stop taking your work home.",
    ],
)
def test_supportive_replies_are_not_replaced(text: str) -> None:
    reply = ChatReply(text, safety_routed=False)

    assert screen_provider_reply(reply) is reply
