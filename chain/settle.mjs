/**
 * Merchant-side x402 settlement: submit a buyer's EIP-3009 authorization
 * to the token contract on Celo mainnet and return the transaction hash.
 *
 * Reads one JSON job from stdin:
 *   {"token": "0x...", "authorization": {from,to,value,validAfter,
 *    validBefore,nonce}, "signature": "0x..."}
 * The merchant key (see merchant-key.mjs) pays the gas; the settlement
 * calldata carries the ERC-8021 attribution suffix like every other
 * transaction this project sends.
 */

import { readFileSync } from "node:fs";
import { ethers } from "ethers";
import { CELO_RPC } from "./unlock.mjs";
import { withAttribution } from "./erc8021.mjs";

const chunks = [];
for await (const chunk of process.stdin) chunks.push(chunk);
const job = JSON.parse(Buffer.concat(chunks).toString("utf8"));

const keyPath = `${process.env.HOME}/.ownerasleep-pays/merchant-key.json`;
const saved = JSON.parse(readFileSync(keyPath, "utf8"));
const provider = new ethers.JsonRpcProvider(CELO_RPC);
const merchant = new ethers.Wallet(saved.privateKey, provider);

const auth = job.authorization;
const sig = ethers.Signature.from(job.signature);
const iface = new ethers.Interface([
  "function transferWithAuthorization(address from, address to, uint256 value, uint256 validAfter, uint256 validBefore, bytes32 nonce, uint8 v, bytes32 r, bytes32 s)",
]);
const data = withAttribution(iface.encodeFunctionData("transferWithAuthorization", [
  auth.from, auth.to, BigInt(auth.value), BigInt(auth.validAfter),
  BigInt(auth.validBefore), auth.nonce, sig.v, sig.r, sig.s,
]));
const tx = await merchant.sendTransaction({ to: job.token, data });
const receipt = await tx.wait();
console.log(JSON.stringify({ txHash: receipt.hash, block: receipt.blockNumber }));
