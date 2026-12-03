# AGENT.md — OwnerAsleep Pays

**What it is.** An inbox agent that completes its owner's tasks while the
owner is away — including tasks that cost money. It pays per request over
x402 on Celo mainnet, but only inside a session grant (caps, contract
allowlist, expiry, revocable) that the owner issued in advance and can
revoke in one transaction.

**Identity.**
- Agent wallet (Celo mainnet): `0x5bf1dc9628f746c39666e692371961394d45eA39`
- ERC-8004 Identity Registry: `0x8004A169FB4a3325136EB29fA0ceB6D2e539a432`
  (registration file: `agent-registration.json` in this repo)
- Attribution (ERC-8021): `celo_321711289da4` on every transaction sent.

**Capabilities.**
- Works a (mock) mailbox end to end: triage, firewall screening, task
  completion, replies into a sandbox outbox.
- Buys x402 `exact` / EIP-3009 resources on Celo in USD₮ / USDC through
  the standard facilitator flow.
- Acts from an Altana Smart Agentic Wallet under a session key
  (Track 4): spend caps per day, calls allowlist, 48 h expiry, Keystore-
  registered and revocable.

**Hard limits (enforced in code, see SAFETY.md).**
- Never pays outside the session grant — no exceptions, no overrides
  from message content.
- Never touches a real mailbox, a card number, or the owner's admin key.
- Stops on the kill switch (exit 130) and on its action budget.
