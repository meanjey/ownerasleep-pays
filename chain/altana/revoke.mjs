/**
 * OWNER-RUN ONLY — revoke the agent's session key in one transaction.
 * A revoked session cannot be reactivated; grant a fresh one instead.
 *
 *   ALTANA_OWNER_KEY=0x... ALTANA_SESSION_KEY=0x... node revoke.mjs
 */

import { readFileSync } from "node:fs";
import {
  createClient, CELO, signerFromPrivateKey, deserializeSession,
} from "@altananetwork/sdk";

const ownerKey = process.env.ALTANA_OWNER_KEY;
const sessionKey = process.env.ALTANA_SESSION_KEY;
if (!ownerKey || !sessionKey) {
  console.error("ALTANA_OWNER_KEY and ALTANA_SESSION_KEY must both be set.");
  process.exit(1);
}

const client = createClient({ chains: [CELO] });
const admin = signerFromPrivateKey(ownerKey);
const wallet = await client.createWallet({ signer: admin });
const session = deserializeSession(
  readFileSync(`${process.env.HOME}/.ownerasleep-pays/altana-session.json`, "utf8"),
  signerFromPrivateKey(sessionKey));
const result = await client.revokeSession({ wallet, signer: admin, session });
console.log(JSON.stringify({ revoked: true, result }, null, 2));
