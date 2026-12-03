/** Print the agent wallet's Celo mainnet balances (CELO / USDt / USDC). */

import { ethers } from "ethers";
import { unlockWallet, CELO_RPC, AGENT_ADDRESS } from "./unlock.mjs";

const ERC20 = ["function balanceOf(address) view returns (uint256)",
               "function decimals() view returns (uint8)",
               "function symbol() view returns (string)"];
const TOKENS = [
  "0x48065fbBE25f71C9282ddf5e1cD6D6A887483D5e", // USDt on Celo
  "0xcebA9300f2b948710d2653dD7B07f33A8B32118C", // USDC on Celo
];

const provider = new ethers.JsonRpcProvider(CELO_RPC);
const celo = await provider.getBalance(AGENT_ADDRESS);
const out = { address: AGENT_ADDRESS, CELO: ethers.formatEther(celo) };
for (const address of TOKENS) {
  const token = new ethers.Contract(address, ERC20, provider);
  const [balance, decimals, symbol] = await Promise.all([
    token.balanceOf(AGENT_ADDRESS), token.decimals(), token.symbol()]);
  out[symbol] = ethers.formatUnits(balance, decimals);
}
console.log(JSON.stringify(out, null, 2));
