/**
 * Register the agent on the ERC-8004 Identity Registry, Celo mainnet.
 *
 * - Registry: the canonical ERC-8004 deployment (name() == "AgentIdentity",
 *   verified by eth_call before this script was written).
 * - Call: register(agentURI) — the calldata carries the ERC-8021
 *   attribution suffix, so this first transaction is already tagged.
 * - The agentURI points at agent-registration.json in the public repo.
 * - Prints {txHash, agentId} — the agentId is the ERC-721 token id from
 *   the mint Transfer log in the receipt.
 *
 * Requires gas: the wallet needs a little CELO (faucet) first.
 */

import { ethers } from "ethers";
import { unlockWallet, CELO_RPC } from "./unlock.mjs";
import { withAttribution } from "./erc8021.mjs";

export const IDENTITY_REGISTRY = "0x8004A169FB4a3325136EB29fA0ceB6D2e539a432";
const AGENT_URI = process.env.AGENT_URI ||
  "https://raw.githubusercontent.com/meanjey/ownerasleep-pays/main/agent-registration.json";

const provider = new ethers.JsonRpcProvider(CELO_RPC);
const wallet = await unlockWallet(true);
const balance = await provider.getBalance(wallet.address);
if (balance === 0n) {
  console.error("wallet holds 0 CELO — claim the faucet before registering");
  process.exit(2);
}

const iface = new ethers.Interface([
  "function register(string agentURI) returns (uint256 agentId)",
]);
const data = withAttribution(iface.encodeFunctionData("register", [AGENT_URI]));
const tx = await wallet.sendTransaction({ to: IDENTITY_REGISTRY, data });
console.log(JSON.stringify({ sent: tx.hash }));
const receipt = await tx.wait();
const transferTopic = ethers.id("Transfer(address,address,uint256)");
let agentId = null;
for (const log of receipt.logs) {
  if (log.address.toLowerCase() === IDENTITY_REGISTRY.toLowerCase() &&
      log.topics[0] === transferTopic &&
      log.topics[1] === "0x" + "0".repeat(64)) {
    agentId = BigInt(log.topics[3]).toString();
  }
}
console.log(JSON.stringify({
  txHash: receipt.hash, block: receipt.blockNumber,
  registry: IDENTITY_REGISTRY, agentId,
}));
