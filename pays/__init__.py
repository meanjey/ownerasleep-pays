"""OwnerAsleep Pays — an inbox agent that can spend, inside a cage.

The agent reads task mail from a local mock mailbox, screens every message
through an injection firewall, and when a task needs a paid resource it buys
it over x402 on Celo mainnet — but only inside the limits of a session grant
its owner issued: a per-payment cap, a total cap, a contract allowlist and
an expiry, all checked in code before anything is signed.
"""

__version__ = "0.1.0"
