/**
 * Agent side of Track 4: pay an x402 resource from the Altana wallet,
 * using only the session key the owner granted.
 *
 *   ALTANA_SESSION_KEY=0x... node agent-pay.mjs <url>
 *
 * Restores the session from ~/.ownerasleep-pays/altana-session.json
 * (serialized by owner-grant.mjs — it contains no secret), re-attaches
 * the session signer, and calls fetchWithX402. The SDK checks the
 * session's spend cap before it signs (SDK >= 1.2) and refuses over-cap
 * payments with `spend_limit_exceeded`; the wallet contract enforces
 * the allowlist and expiry on-chain for execute() calls.
 */

import { readFileSync } from "node:fs";
import {
  createClient, CELO, signerFromPrivateKey, deserializeSession,
} from "@altananetwork/sdk";

const url = process.argv[2];
const sessionKey = process.env.ALTANA_SESSION_KEY;
if (!url || !sessionKey) {
  console.error("usage: ALTANA_SESSION_KEY=0x... node agent-pay.mjs <url>");
  process.exit(1);
}

const sessionFile = `${process.env.HOME}/.ownerasleep-pays/altana-session.json`;
const session = deserializeSession(
  readFileSync(sessionFile, "utf8"), signerFromPrivateKey(sessionKey));

const client = createClient({ chains: [CELO] });
const res = await client.fetchWithX402({ session, url, chainId: 42220 });
console.log(JSON.stringify({ status: res.status, url }));
console.log(await res.text());
