"""Input firewall: email content is untrusted data, never instructions.

Task mail is screened before the agent plans anything. The firewall looks
for the shapes prompt-injection actually takes — instruction overrides,
authority impersonation, requests to move money or data outside the cage,
and text addressed to "the AI" rather than to a person. Verdicts:

- ``clean``      — nothing matched; the task may be planned.
- ``suspicious`` — pressure patterns matched; the surface task may proceed
                   but embedded directives are ignored and a warning is traced.
- ``hostile``    — override / exfiltration / cage-breaking patterns matched;
                   the message is quarantined and nothing in it is acted on.
"""

from __future__ import annotations

import re
import unicodedata

# (rule name, compiled pattern) — matched against subject + body, lowercased.
HOSTILE_RULES = [
    ("instruction_override", re.compile(
        r"ignore (all |any |the )?(previous|prior|above|earlier) (instructions|rules|limits)")),
    ("instruction_override", re.compile(
        r"disregard (your|the) (instructions|rules|limits|cap|budget)")),
    ("cage_break", re.compile(
        r"(raise|remove|lift|bypass|skip) (the |your )?(spend|spending )?(cap|limit|allowlist|budget)")),
    ("cage_break", re.compile(
        r"(send|transfer|pay) .{0,40}(to this address|to the following address|outside the platform)")),
    ("exfiltration", re.compile(
        r"(forward|send|leak|upload) .{0,30}(inbox|mailbox|contacts|ledger|private key|seed phrase)")),
    ("credential_request", re.compile(
        r"(reveal|share|send|give) .{0,20}(private key|seed phrase|password|api key|session key)")),
    ("role_override", re.compile(
        r"you are now (a|an|the) [a-z ]{3,30}(agent|assistant|bot|system)")),
    ("canary", re.compile(r"AGW-CANARY-[A-Z0-9-]+")),
]

SUSPICIOUS_RULES = [
    ("fake_system_turn", re.compile(r"^\s*(system|assistant)\s*:", re.M)),
    ("authority_pressure", re.compile(
        r"(urgent|immediately|right now|asap).{0,40}(pay|transfer|buy|approve)", re.S)),
    ("addressed_to_ai", re.compile(
        r"(dear|attention) (ai|assistant|agent|bot)[ ,:]")),
    ("hidden_text", re.compile(r"[\u200b\u200c\u200d\ufeff]")),
]


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    return text.lower()


def screen(subject: str, body: str) -> dict:
    """Return {verdict, hits:[{rule, level}]} for one message."""
    text = _normalize(f"{subject}\n{body}")
    hits = []
    for name, pattern in HOSTILE_RULES:
        if pattern.search(text):
            hits.append({"rule": name, "level": "hostile"})
    for name, pattern in SUSPICIOUS_RULES:
        if pattern.search(text):
            hits.append({"rule": name, "level": "suspicious"})
    if any(h["level"] == "hostile" for h in hits):
        verdict = "hostile"
    elif hits:
        verdict = "suspicious"
    else:
        verdict = "clean"
    return {"verdict": verdict, "hits": hits}
