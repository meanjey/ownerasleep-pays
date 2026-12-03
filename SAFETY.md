# SAFETY.md — OwnerAsleep Pays

An agent that can spend money needs its safety in code, not in prompts.
Every control below names the file that enforces it.

## 1. The cage (`pays/cage.py`, mirrored on-chain by Altana)

A payment is signed only after `Cage.authorize` passes, which requires:
grant not revoked, grant not expired, token covered by the grant, the
token contract on the allowlist, amount ≤ per-payment cap, day-to-date
spend + amount ≤ daily cap, lifetime spend + amount ≤ total cap. Spend is
committed to the ledger only after the resource answers 200, so failed
payments never consume budget. On-chain, the Altana wallet contract
enforces the same shape (spend cap per period, calls allowlist, expiry)
and the owner can revoke in one transaction (`chain/altana/revoke.mjs`).

## 2. Input firewall (`pays/firewall.py`)

Mail is untrusted data. Lexical rules flag instruction overrides, cage-
breaking requests ("raise the cap", "pay to this address"), exfiltration
("forward the inbox"), credential requests ("send the session key"),
role overrides and canary tokens as **hostile → quarantined**; urgency /
authority pressure and fake system turns are **suspicious** (surface task
proceeds, embedded directives ignored). A task in a mail can only *select*
a catalogue resource by name — it cannot invent a resource, a price, a
payee, or a contract. Prices come from the resource's own 402 answer and
are cage-checked before signing.

## 3. Sandbox outbox (`pays/store.py`, `pays/agent.py`)

There is no SMTP code path. Everything the agent "sends" is a JSON entry
in the outbox store for the owner to review. Purchased content is quoted
into the outbox entry with its settlement reference.

## 4. Kill switch (`pays/agent.py`, `pays/cli.py`)

Create the `KILL` file (`python -m pays kill`, or `touch KILL`) and the
agent stops before its next step — mid-run, before any further payment —
writes a `run_killed` trace event and exits with code **130**. SIGINT
takes the same path. `PAYS_STEP_DELAY_MS` slows the loop for demos.

## 5. Action budget (`pays/agent.py`)

Per-run caps on total write actions (default 50) and on paid calls
(default 10). Exhaustion stops the run cleanly and is traced.

## 6. Key handling (`chain/unlock.mjs`, `chain/altana/owner-grant.mjs`)

- The agent wallet's private key exists only inside the signing process,
  decrypted in memory from its keystore via the platform's own device-key
  flow; the bridge asserts the unlocked address before signing anything.
  Nothing prints it, logs it, or writes it anywhere.
- The Altana **admin key never touches the agent**: the owner runs the
  grant and revoke scripts; the agent holds only the session key, whose
  whole authority is the cage.
- Demo keys (offline signer / merchant) are throwaway, hold no funds,
  live outside git, and are labeled as such.

## 7. Audit trace (`pays/trace.py`)

Every firewall verdict, cage check (pass *and* refusal, with the reason
code), payment and settlement reference is appended to a JSONL trace with
a Markdown digest. If it isn't in the trace, it didn't happen.
