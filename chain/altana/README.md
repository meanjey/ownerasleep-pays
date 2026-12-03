# Track 4 — Altana Smart Agentic Wallet

The agent acts from a non-custodial Altana Smart Agentic Wallet on Celo
mainnet. The owner keeps the admin key; the agent holds only a session
key whose limits the chain enforces.

## The grant (exactly what the owner issues)

| Limit | Value |
|---|---|
| Calls allowlist | USD₮ `0x48065fbBE25f71C9282ddf5e1cD6D6A887483D5e`, USDC `0xcebA9300f2b948710d2653dD7B07f33A8B32118C` |
| Spend cap | 0.20 USD₮ per day, 0.20 USDC per day (200,000 micro-units each) |
| x402 tokens | USD₮, USDC (Permit2 + signature-checker approvals set in the grant intent) |
| Relay fee token | USD₮ / USDC |
| Expiry | 48 hours from the grant |
| Registration | Session key registered in Altana's public Keystore (verifiable via `isValidKey`) |
| Revocation | One owner transaction (`revoke.mjs`); a revoked session can never be reactivated |

These are the same numbers the agent's local cage enforces in
`pays/cage.py` (seeded in `pays/seed.py`), so the offline demo and the
on-chain grant are one policy with two enforcers.

## Who runs what

```bash
# OWNER (admin key stays on the owner's machine):
ALTANA_OWNER_KEY=0x... node owner-grant.mjs
#   → prints the Altana wallet address, the grant tx, and the session
#     key (once). Serialized session (no secret) lands in
#     ~/.ownerasleep-pays/altana-session.json.

# AGENT (session key only):
ALTANA_SESSION_KEY=0x... node agent-pay.mjs https://resource.example/paid-endpoint

# OWNER, any time:
ALTANA_OWNER_KEY=0x... ALTANA_SESSION_KEY=0x... node revoke.mjs
```

Before the grant, the Altana wallet needs a little CELO (the Keystore
registration fee is paid in CELO) and its working balance in USD₮/USDC.
Fund it at the address `owner-grant.mjs` prints — the faucet-funded
agent wallet can send the CELO with `../send-celo.mjs`.

Notes from the Altana docs that shaped this setup:
- Set both `calls` and `spend`; an omitted `calls` is unrestricted.
- The wallet contract does not cap x402 payments by itself; from SDK
  1.2.0 `fetchWithX402` checks the session's spend caps before signing.
- Periods run on the UTC clock (a day starts 00:00 UTC) — the local
  cage uses the same convention.
