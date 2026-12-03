/**
 * Send a small CELO transfer from the agent wallet, tagged with the
 * ERC-8021 attribution suffix (in the data field — plain transfers have
 * no calldata, so the suffix rides alone and is ignored by the protocol).
 *
 * Usage: node send-celo.mjs <toAddress> <amountCelo> [purpose]
 * Used to fund the demo merchant's gas from the agent wallet after the
 * faucet lands. Prints {txHash}.
 */

import { ethers } from "ethers";
import { unlockWallet } from "./unlock.mjs";
import { attributionSuffix } from "./erc8021.mjs";

const [to, amount] = process.argv.slice(2);
if (!to || !amount) {
  console.error("usage: node send-celo.mjs <toAddress> <amountCelo>");
  process.exit(1);
}
const wallet = await unlockWallet(true);
const tx = await wallet.sendTransaction({
  to,
  value: ethers.parseEther(amount),
  data: "0x" + attributionSuffix(),
});
const receipt = await tx.wait();
console.log(JSON.stringify({ txHash: receipt.hash, to, amountCelo: amount }));
