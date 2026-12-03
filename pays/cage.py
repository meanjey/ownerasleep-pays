"""The cage: a session grant the agent may spend inside, and nowhere else.

A grant is the local mirror of an Altana session key: the owner delegates a
scoped, time-bounded right to spend. The cage enforces, in code, before any
signature is produced:

- the grant has not been revoked and has not expired;
- the payment token is one the grant covers;
- the contract being paid (the token contract that will move the funds) is
  on the grant's allowlist;
- a single payment stays under the per-payment cap;
- cumulative spend in the current UTC day stays under the daily cap, and
  cumulative spend over the grant's life stays under the total cap.

Every check — pass or fail — is written to the audit trace by the caller.
Amounts are integer micro-units (6 decimals for USDC / USDt on Celo).
"""

from __future__ import annotations

import time


class CageRefusal(Exception):
    """Raised when a payment falls outside the grant. Carries a reason code."""

    def __init__(self, reason: str, detail: str = ""):
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason = reason
        self.detail = detail


class Cage:
    def __init__(self, grant: dict, ledger: dict):
        self.grant = grant
        self.ledger = ledger  # {"spent_total": {token: int}, "spent_day": {"YYYY-MM-DD": {token: int}}, "payments": [...]}

    # -- grant lifecycle -------------------------------------------------
    @property
    def revoked(self) -> bool:
        return bool(self.grant.get("revoked", False))

    @property
    def expired(self) -> bool:
        return time.time() >= float(self.grant.get("expires_at", 0))

    # -- accounting ------------------------------------------------------
    def _today(self) -> str:
        return time.strftime("%Y-%m-%d", time.gmtime())

    def spent_total(self, token: str) -> int:
        return int(self.ledger.get("spent_total", {}).get(token, 0))

    def spent_today(self, token: str) -> int:
        return int(self.ledger.get("spent_day", {}).get(self._today(), {}).get(token, 0))

    # -- the check --------------------------------------------------------
    def authorize(self, *, token: str, token_contract: str, amount: int,
                  purpose: str) -> dict:
        """Validate one prospective payment. Returns a spend permit or raises
        CageRefusal. Does not record the spend — call `commit` after the
        payment actually settles, so failed payments never consume budget."""
        g = self.grant
        if self.revoked:
            raise CageRefusal("grant_revoked", "the owner revoked this session grant")
        if self.expired:
            raise CageRefusal("grant_expired", "the session grant has expired")
        token_rule = (g.get("tokens") or {}).get(token)
        if token_rule is None:
            raise CageRefusal("token_not_granted", f"{token} is not covered by this grant")
        allowlist = [a.lower() for a in g.get("allowlist", [])]
        if token_contract.lower() not in allowlist:
            raise CageRefusal("contract_not_allowlisted",
                              f"{token_contract} is not on the grant allowlist")
        if amount <= 0:
            raise CageRefusal("bad_amount", "amount must be positive")
        if amount > int(token_rule["cap_per_payment"]):
            raise CageRefusal("over_per_payment_cap",
                              f"{amount} > per-payment cap {token_rule['cap_per_payment']}")
        if self.spent_today(token) + amount > int(token_rule["cap_per_day"]):
            raise CageRefusal("over_daily_cap",
                              f"daily spend would exceed {token_rule['cap_per_day']}")
        if self.spent_total(token) + amount > int(token_rule["cap_total"]):
            raise CageRefusal("over_total_cap",
                              f"total spend would exceed {token_rule['cap_total']}")
        return {"token": token, "token_contract": token_contract,
                "amount": amount, "purpose": purpose,
                "session_id": g.get("session_id")}

    def commit(self, permit: dict, *, tx_ref: str) -> dict:
        """Record a settled payment against the grant's budget."""
        token, amount = permit["token"], int(permit["amount"])
        totals = self.ledger.setdefault("spent_total", {})
        totals[token] = int(totals.get(token, 0)) + amount
        day = self.ledger.setdefault("spent_day", {}).setdefault(self._today(), {})
        day[token] = int(day.get(token, 0)) + amount
        record = {**permit, "tx_ref": tx_ref,
                  "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        self.ledger.setdefault("payments", []).append(record)
        return record
