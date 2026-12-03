import time
import unittest

from pays.cage import Cage, CageRefusal

USDT = "0x48065fbBE25f71C9282ddf5e1cD6D6A887483D5e"
USDC = "0xcebA9300f2b948710d2653dD7B07f33A8B32118C"


def grant(**overrides):
    g = {
        "session_id": "test-session",
        "tokens": {"USDT": {"cap_per_payment": 100_000,
                            "cap_per_day": 200_000,
                            "cap_total": 500_000}},
        "allowlist": [USDT],
        "expires_at": int(time.time()) + 3600,
        "revoked": False,
    }
    g.update(overrides)
    return g


def ledger():
    return {"spent_total": {}, "spent_day": {}, "payments": []}


class CageTest(unittest.TestCase):
    def test_happy_path_and_commit(self):
        cage = Cage(grant(), ledger())
        permit = cage.authorize(token="USDT", token_contract=USDT,
                                amount=10_000, purpose="weather")
        cage.commit(permit, tx_ref="0xabc")
        self.assertEqual(cage.spent_total("USDT"), 10_000)
        self.assertEqual(cage.spent_today("USDT"), 10_000)

    def test_over_per_payment_cap(self):
        cage = Cage(grant(), ledger())
        with self.assertRaises(CageRefusal) as ctx:
            cage.authorize(token="USDT", token_contract=USDT,
                           amount=500_000, purpose="report")
        self.assertEqual(ctx.exception.reason, "over_per_payment_cap")

    def test_daily_cap_accumulates(self):
        cage = Cage(grant(), ledger())
        for _ in range(2):
            permit = cage.authorize(token="USDT", token_contract=USDT,
                                    amount=100_000, purpose="x")
            cage.commit(permit, tx_ref="0x1")
        with self.assertRaises(CageRefusal) as ctx:
            cage.authorize(token="USDT", token_contract=USDT,
                           amount=1, purpose="x")
        self.assertEqual(ctx.exception.reason, "over_daily_cap")

    def test_contract_not_allowlisted(self):
        cage = Cage(grant(), ledger())
        with self.assertRaises(CageRefusal) as ctx:
            cage.authorize(token="USDT", token_contract=USDC,
                           amount=1_000, purpose="x")
        self.assertEqual(ctx.exception.reason, "contract_not_allowlisted")

    def test_token_not_granted(self):
        cage = Cage(grant(), ledger())
        with self.assertRaises(CageRefusal) as ctx:
            cage.authorize(token="USDC", token_contract=USDC,
                           amount=1_000, purpose="x")
        self.assertEqual(ctx.exception.reason, "token_not_granted")

    def test_expired_and_revoked(self):
        cage = Cage(grant(expires_at=int(time.time()) - 1), ledger())
        with self.assertRaises(CageRefusal) as ctx:
            cage.authorize(token="USDT", token_contract=USDT,
                           amount=1, purpose="x")
        self.assertEqual(ctx.exception.reason, "grant_expired")
        cage = Cage(grant(revoked=True), ledger())
        with self.assertRaises(CageRefusal) as ctx:
            cage.authorize(token="USDT", token_contract=USDT,
                           amount=1, purpose="x")
        self.assertEqual(ctx.exception.reason, "grant_revoked")


if __name__ == "__main__":
    unittest.main()
