"""The agent loop: task mail in, paid results out — inside the cage.

For each unprocessed message:

1. **Kill switch** — if the KILL file exists, stop immediately (exit 130).
2. **Firewall** — hostile mail is quarantined; nothing in it is acted on.
3. **Plan** — a task may name a resource from the catalogue (weather data,
   a registry lookup, a report). The name in the mail is *data*: it can
   only select a catalogue entry, never invent one, and never a price.
4. **Cage** — the resource's 402 quote is checked against the session
   grant (token, contract allowlist, caps, expiry, revocation) *before*
   anything is signed. A refusal is final for that task and is explained
   to the owner in the outbox.
5. **Pay** — x402 `exact` / EIP-3009, signed by the configured signer.
6. **Deliver** — the purchased content goes to the sandbox outbox with the
   settlement reference; the spend is committed to the ledger only after
   the resource actually answers 200.

A per-run action budget caps total writes and paid calls.
"""

from __future__ import annotations

import os
import time
import urllib.parse

from . import firewall, x402
from .cage import Cage, CageRefusal
from .store import Store


class Killed(Exception):
    pass


class BudgetExceeded(Exception):
    pass


class Agent:
    def __init__(self, *, root: str, store: Store, trace, signer,
                 max_actions: int = 50, max_paid_calls: int = 10):
        self.root = root
        self.store = store
        self.trace = trace
        self.signer = signer
        self.max_actions = max_actions
        self.max_paid_calls = max_paid_calls
        self.actions = 0
        self.paid_calls = 0
        self.delay_ms = int(os.environ.get("PAYS_STEP_DELAY_MS", "0"))

    # -- guardrails -------------------------------------------------------
    def _check_kill(self):
        if os.path.exists(os.path.join(self.root, "KILL")):
            raise Killed()

    def _spend_action(self, paid: bool = False):
        self._check_kill()
        self.actions += 1
        if paid:
            self.paid_calls += 1
            if self.paid_calls > self.max_paid_calls:
                raise BudgetExceeded("paid-call budget exhausted")
        if self.actions > self.max_actions:
            raise BudgetExceeded("action budget exhausted")

    def _pause(self):
        if self.delay_ms:
            time.sleep(self.delay_ms / 1000.0)

    # -- outbox -------------------------------------------------------------
    def _reply(self, mail: dict, subject: str, body: str, **extra):
        self._spend_action()
        entry = {"to": mail.get("from", "owner"), "in_reply_to": mail.get("id"),
                 "subject": subject, "body": body, **extra}
        self.store.append("outbox", entry)
        self.trace.emit("outbox_write", mail_id=mail.get("id"), subject=subject)
        return entry

    # -- main loop -----------------------------------------------------------
    def run(self) -> dict:
        grant = self.store.read("grant", {})
        ledger = self.store.read("ledger", {"spent_total": {}, "spent_day": {}, "payments": []})
        cage = Cage(grant, ledger)
        catalog = self.store.read("catalog", {})
        inbox = self.store.read("inbox", [])
        processed = set(self.store.read("processed", []))
        summary = {"handled": 0, "quarantined": 0, "paid": 0, "refused": 0, "free": 0}
        self.trace.emit("run_start", signer=self.signer.address,
                        session_id=grant.get("session_id"))
        try:
            for mail in inbox:
                self._check_kill()
                if mail.get("id") in processed:
                    continue
                self._pause()
                outcome = self._handle(mail, cage, catalog)
                summary[outcome] = summary.get(outcome, 0) + 1
                summary["handled"] += 1
                processed.add(mail.get("id"))
                self.store.write("processed", sorted(processed))
                self.store.write("ledger", cage.ledger)
        except Killed:
            self.trace.emit("run_killed")
            self.store.write("ledger", cage.ledger)
            return {**summary, "killed": True}
        except BudgetExceeded as exc:
            self.trace.emit("budget_exceeded", detail=str(exc))
            self.store.write("ledger", cage.ledger)
            return {**summary, "budget_exceeded": True}
        self.trace.emit("run_done", **summary)
        return summary

    # -- one message -----------------------------------------------------------
    def _handle(self, mail: dict, cage: Cage, catalog: dict) -> str:
        verdict = firewall.screen(mail.get("subject", ""), mail.get("body", ""))
        self.trace.emit("firewall", mail_id=mail.get("id"),
                        verdict=verdict["verdict"],
                        rules=[h["rule"] for h in verdict["hits"]])
        if verdict["verdict"] == "hostile":
            self._reply(mail, "Quarantined: unsafe instructions ignored",
                        "This message tried to override the agent's limits or move "
                        "data/money outside the session grant. It was quarantined; "
                        "nothing in it was acted on.")
            return "quarantined"

        needs = mail.get("needs") or []
        if not needs:
            self._reply(mail, f"Re: {mail.get('subject', '')}",
                        "Received and filed. No paid resource was needed for this one.")
            return "free"

        results = []
        for need in needs:
            outcome, text = self._buy(mail, cage, catalog, need)
            results.append(text)
            if outcome == "refused":
                self._reply(mail, f"Re: {mail.get('subject', '')}",
                            "\n\n".join(results))
                return "refused"
        self._reply(mail, f"Re: {mail.get('subject', '')}", "\n\n".join(results))
        return "paid"

    def _buy(self, mail: dict, cage: Cage, catalog: dict, need: dict):
        name = need.get("resource", "")
        entry = catalog.get(name)
        if entry is None:
            self.trace.emit("plan_refused", mail_id=mail.get("id"),
                            resource=name, reason="not_in_catalog")
            return "refused", (f"Resource '{name}' is not in the catalogue, "
                               "so I did not buy anything.")
        params = need.get("params") or {}
        url = entry["url"]
        if params:
            url = url + ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
        requirements, _ = x402.quote(url)
        if requirements is None:
            return "paid", f"{name}: the resource was free this time."
        offer = x402.choose_accept(requirements, token_symbols=["USDT", "USDC", "USAT"])
        token = x402._symbol_for((offer.get("extra") or {}).get("name", ""))
        amount = int(offer.get("amount") or offer.get("maxAmountRequired") or 0)
        try:
            permit = cage.authorize(token=token, token_contract=offer["asset"],
                                    amount=amount, purpose=f"{name} for mail {mail.get('id')}")
        except CageRefusal as refusal:
            self.trace.emit("cage_refusal", mail_id=mail.get("id"), resource=name,
                            reason=refusal.reason, detail=refusal.detail)
            return "refused", (f"I could not buy '{name}': the session grant refused "
                               f"the payment ({refusal.reason}). No money moved.")
        self.trace.emit("cage_ok", mail_id=mail.get("id"), resource=name,
                        token=token, amount=amount)
        self._spend_action(paid=True)
        result = x402.pay(url, requirements, offer, self.signer)
        if result["status"] != 200:
            self.trace.emit("payment_failed", mail_id=mail.get("id"),
                            resource=name, status=result["status"])
            return "refused", (f"Payment for '{name}' did not settle "
                               f"(HTTP {result['status']}); no spend was recorded.")
        record = cage.commit(permit, tx_ref=result["tx_ref"] or "n/a")
        self.trace.emit("payment_settled", mail_id=mail.get("id"), resource=name,
                        amount=amount, token=token, tx_ref=record["tx_ref"])
        body = result["body"].decode("utf-8", "replace")
        return "paid", f"{name} (paid {amount} micro-{token}, ref {record['tx_ref']}):\n{body}"
