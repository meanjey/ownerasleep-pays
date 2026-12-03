/**
 * Signer bridge for the Python agent.
 *
 * Reads one JSON job from stdin:
 *   {"op": "address"}
 *   {"op": "sign", "domain": {...}, "types": {...}, "primaryType": "...",
 *    "message": {...}}
 * Writes one JSON line to stdout: {"address": ...} or
 * {"address": ..., "signature": ...}. The wallet is unlocked in this
 * process via unlock.mjs; no key material crosses the bridge.
 */

import { unlockWallet } from "./unlock.mjs";

const chunks = [];
for await (const chunk of process.stdin) chunks.push(chunk);
const job = JSON.parse(Buffer.concat(chunks).toString("utf8"));

const wallet = await unlockWallet(false);
if (job.op === "address") {
  console.log(JSON.stringify({ address: wallet.address }));
} else if (job.op === "sign") {
  const types = { ...job.types };
  delete types.EIP712Domain; // ethers adds the domain type itself
  const signature = await wallet.signTypedData(
    job.domain, types, job.message);
  console.log(JSON.stringify({ address: wallet.address, signature }));
} else {
  console.error(`unknown op: ${job.op}`);
  process.exit(1);
}
