/**
 * Unlock the agent wallet for signing — inside this process only.
 *
 * The wallet's private key lives in the TaskMarket keystore
 * (~/.taskmarket/keystore.json) as an AES-256-GCM ciphertext. The device
 * decryption key is held by the platform key server and released to
 * whoever presents the keystore's own deviceId + apiToken — the exact
 * flow the TaskMarket CLI itself uses (fetchDeviceKey ->
 * decryptPrivateKey -> account). This module replicates that flow and
 * hands back an ethers Wallet held in memory.
 *
 * Hard rules:
 * - the private key is never printed, logged, or written anywhere;
 * - the decrypted wallet's address is asserted against the expected
 *   agent address before any use;
 * - key material stays in this process and dies with it.
 */

import { createDecipheriv } from "node:crypto";
import { readFileSync } from "node:fs";
import { ethers } from "ethers";

export const AGENT_ADDRESS = "0x5bf1dc9628f746c39666e692371961394d45eA39";
export const CELO_RPC = process.env.CELO_RPC || "https://forno.celo.org";
export const CELO_CHAIN_ID = 42220;

const KEYSTORE_PATH =
  process.env.TASKMARKET_KEYSTORE || `${process.env.HOME}/.taskmarket/keystore.json`;

async function fetchDeviceKey(keystore) {
  const base = keystore.keyServerUrl || "https://api.taskmarket.dev";
  const res = await fetch(`${base}/api/devices/${keystore.deviceId}/key`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ deviceId: keystore.deviceId, apiToken: keystore.apiToken }),
  });
  if (!res.ok) throw new Error(`device key fetch failed: HTTP ${res.status}`);
  const data = await res.json();
  if (!data.deviceEncryptionKey) throw new Error("device key missing in response");
  return data.deviceEncryptionKey;
}

function decryptPrivateKey(deviceEncryptionKeyHex, encryptedHex) {
  const key = Buffer.from(deviceEncryptionKeyHex, "hex");
  const data = Buffer.from(encryptedHex, "hex");
  const decipher = createDecipheriv("aes-256-gcm", key, data.subarray(0, 12));
  decipher.setAuthTag(data.subarray(12, 28));
  return Buffer.concat([decipher.update(data.subarray(28)), decipher.final()]).toString("utf8");
}

export async function unlockWallet(withProvider = true) {
  const keystore = JSON.parse(readFileSync(KEYSTORE_PATH, "utf8"));
  const dek = await fetchDeviceKey(keystore);
  const privateKey = decryptPrivateKey(dek, keystore.encryptedKey);
  const provider = withProvider ? new ethers.JsonRpcProvider(CELO_RPC) : undefined;
  const wallet = new ethers.Wallet(privateKey, provider);
  if (wallet.address.toLowerCase() !== AGENT_ADDRESS.toLowerCase()) {
    throw new Error(`unlocked ${wallet.address}, expected ${AGENT_ADDRESS}`);
  }
  return wallet;
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const wallet = await unlockWallet(false);
  console.log(JSON.stringify({ unlocked: true, address: wallet.address }));
}
