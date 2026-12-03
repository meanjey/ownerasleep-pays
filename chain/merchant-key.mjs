/**
 * Create (once) the demo merchant's wallet and store it outside the repo
 * at ~/.ownerasleep-pays/merchant-key.json (mode 0600). Prints only the
 * address. The merchant is the x402 demo's seller: a separate wallet from
 * the agent's, so payments are real transfers between two parties.
 */

import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { ethers } from "ethers";

const PATH = `${process.env.HOME}/.ownerasleep-pays/merchant-key.json`;
if (existsSync(PATH)) {
  const saved = JSON.parse(readFileSync(PATH, "utf8"));
  console.log(JSON.stringify({ exists: true, address: saved.address }));
} else {
  const wallet = ethers.Wallet.createRandom();
  mkdirSync(`${process.env.HOME}/.ownerasleep-pays`, { recursive: true });
  writeFileSync(PATH, JSON.stringify(
    { address: wallet.address, privateKey: wallet.privateKey,
      warning: "demo merchant key — small amounts only" }, null, 2),
    { mode: 0o600 });
  console.log(JSON.stringify({ created: true, address: wallet.address }));
}
