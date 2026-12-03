/**
 * OWNER-RUN ONLY — create the Altana Smart Agentic Wallet and grant the
 * agent its session key. This is the one step that must be the owner's
 * own action: the admin key never leaves the owner's machine, and the
 * agent never sees it.
 *
 * What it does (Celo mainnet):
 *   1. Creates (or loads) the Altana wallet from ALTANA_OWNER_KEY.
 *   2. Grants a session key with exactly the cage this project advertises:
 *        - calls allowlist: the USDt and USDC token contracts only
 *        - spend: USDt 0.20/day and USDC 0.20/day (smallest units, 6 dp)
 *        - x402Tokens: [USDt, USDC] (sets the Permit2 + checker approvals
 *          in the same intent, so the session can pay x402 endpoints)
 *        - expiry: 48 hours from the grant
 *      The grant registers the session key in Altana's public Keystore
 *      (default), so anyone can verify or check its revocation state.
 *   3. Writes the serialized session (NO secret in it) to
 *      ~/.ownerasleep-pays/altana-session.json and prints the session
 *      key ONCE — the owner stores it wherever they keep secrets and
 *      hands it to the agent runtime as ALTANA_SESSION_KEY.
 *
 * Revocation is one call, any time: see revoke.mjs.
 *
 * Usage:
 *   ALTANA_OWNER_KEY=0x... node owner-grant.mjs
 * The wallet needs a little CELO first (Keystore registration fee) —
 * send it from the faucet-funded agent wallet with ../send-celo.mjs,
 * or fund wallet.address from any wallet you control.
 */

import { mkdirSync, writeFileSync } from "node:fs";
import {
  createClient, CELO, signerFromPrivateKey, serializeSession,
} from "@altananetwork/sdk";
import { generatePrivateKey, privateKeyToAccount } from "viem/accounts";

const USDT = "0x48065fbBE25f71C9282ddf5e1cD6D6A887483D5e";
const USDC = "0xcebA9300f2b948710d2653dD7B07f33A8B32118C";
const DAY_USD = 200_000n; // 0.20 of a 6-decimal dollar token, per day

const ownerKey = process.env.ALTANA_OWNER_KEY;
if (!ownerKey) {
  console.error("ALTANA_OWNER_KEY is not set. This script is run by the " +
    "wallet owner, with the owner's own admin key — the agent never runs it.");
  process.exit(1);
}

const client = createClient({ chains: [CELO] });
const admin = signerFromPrivateKey(ownerKey);
const wallet = await client.createWallet({ signer: admin });
console.log(JSON.stringify({ altanaWallet: wallet.address }));

const sessionKey = process.env.ALTANA_SESSION_KEY || generatePrivateKey();
const sessionSigner = signerFromPrivateKey(sessionKey);
const expiry = Math.floor(Date.now() / 1000) + 48 * 3600;

const session = await client.grantSession({
  wallet,
  signer: admin,
  chainId: 42220,
  sessionSigner,
  permissions: {
    calls: [{ to: USDT }, { to: USDC }],
    spend: [
      { token: USDT, limit: DAY_USD, period: "day" },
      { token: USDC, limit: DAY_USD, period: "day" },
    ],
  },
  x402Tokens: [USDT, USDC],
  feeToken: [USDT, USDC],
  expiry,
});

if (session.status !== "granted") {
  console.error("grant did not fully confirm:", 
    JSON.stringify(session.legs.filter((l) => l.status === "FAILED")));
  process.exit(2);
}

mkdirSync(`${process.env.HOME}/.ownerasleep-pays`, { recursive: true });
const outPath = `${process.env.HOME}/.ownerasleep-pays/altana-session.json`;
writeFileSync(outPath, serializeSession(session), { mode: 0o600 });
console.log(JSON.stringify({
  granted: true,
  wallet: wallet.address,
  sessionPublicKey: session.publicKey,
  keyId: session.keyId,
  grantTx: session.transactionHash,
  expiry,
  sessionFile: outPath,
  sessionKeyAddress: privateKeyToAccount(sessionKey).address,
}));
console.log("SESSION KEY (shown once — store it as ALTANA_SESSION_KEY):", sessionKey);
