"""A small x402 merchant: sells data endpoints, settles on Celo.

This is the demo's seller side — a real x402 resource server, not a stub:

- `GET /weather?city=X`     — 0.01 USDt — a one-line weather brief.
- `GET /registry?name=X`    — 0.02 USDt — a company-registry style lookup.

Without a payment header it answers 402 with proper x402 v2 requirements.
With one, it verifies the EIP-3009 authorization exactly as a chain would
(ecrecover over the EIP-712 digest, payTo / amount / validity window /
nonce freshness), then settles:

- mode ``mock``: the settlement is recorded locally and a `mock:` reference
  is returned. Used for the offline end-to-end run.
- mode ``live``: the authorization is submitted on Celo mainnet through
  `chain/settle.mjs` (the merchant's own key calls the token's
  `transferWithAuthorization`), and the real transaction hash is returned
  in the `PAYMENT-RESPONSE` header.

The merchant's payTo is a separate demo-seller wallet — never the agent's.
"""

from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse, parse_qs

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pays.keccak import keccak256  # noqa: E402
from pays.signer import recover_address, typed_data_digest  # noqa: E402
from pays.x402 import TRANSFER_WITH_AUTHORIZATION_TYPES  # noqa: E402

USDT_CELO = "0x48065fbBE25f71C9282ddf5e1cD6D6A887483D5e"
CELO_CHAIN_ID = 42220

CATALOG = {
    "/weather": {"price": 10_000, "resource": "weather brief"},
    "/registry": {"price": 20_000, "resource": "registry lookup"},
    "/report": {"price": 500_000, "resource": "full market report"},
}

_WEATHER = {
    "kaili": "Kaili: 9C, light rain, wind NE 2 — carry an umbrella.",
    "beijing": "Beijing: 3C, clear, wind NW 3 — cold and dry.",
    "guangzhou": "Guangzhou: 24C, humid, scattered showers by evening.",
}
_REGISTRY = {
    "acme logistics ltd": "Acme Logistics Ltd — ACTIVE, incorporated 2019-04-12, registered capital 5,000,000.",
    "beifang freight co": "Beifang Freight Co — ACTIVE, incorporated 2021-09-03, registered capital 1,200,000.",
}


class Merchant:
    def __init__(self, pay_to: str, mode: str = "mock", chain_dir: str = ""):
        self.pay_to = pay_to
        self.mode = mode
        self.chain_dir = chain_dir
        self.used_nonces: set[str] = set()
        self.settlements: list[dict] = []

    def requirements(self, path: str) -> dict:
        item = CATALOG[path]
        return {
            "x402Version": 2,
            "error": "payment required",
            "resource": {"url": path, "description": item["resource"],
                         "mimeType": "application/json"},
            "accepts": [{
                "scheme": "exact",
                "network": "eip155:42220",
                "amount": str(item["price"]),
                "asset": USDT_CELO,
                "payTo": self.pay_to,
                "maxTimeoutSeconds": 300,
                "extra": {"name": "Tether USD", "version": "1",
                          "assetTransferMethod": "eip3009"},
            }],
        }

    def verify(self, path: str, payload: dict) -> dict:
        """Verify a payment payload; returns the authorization or raises."""
        inner = payload.get("payload") or {}
        auth = inner.get("authorization") or {}
        signature = inner.get("signature") or ""
        item = CATALOG[path]
        if int(auth.get("value", 0)) != item["price"]:
            raise ValueError("wrong amount")
        if auth.get("to", "").lower() != self.pay_to.lower():
            raise ValueError("wrong payTo")
        now = int(time.time())
        if not (int(auth.get("validAfter", 0)) <= now <= int(auth.get("validBefore", 0))):
            raise ValueError("authorization outside its validity window")
        nonce = auth.get("nonce", "")
        if nonce in self.used_nonces:
            raise ValueError("nonce already used")
        domain = {"name": "Tether USD", "version": "1",
                  "chainId": CELO_CHAIN_ID, "verifyingContract": USDT_CELO}
        digest = typed_data_digest(domain, "TransferWithAuthorization",
                                   TRANSFER_WITH_AUTHORIZATION_TYPES, auth)
        signer = recover_address(digest, bytes.fromhex(signature[2:]))
        if signer.lower() != auth.get("from", "").lower():
            raise ValueError("signature does not match the payer")
        self.used_nonces.add(nonce)
        return auth

    def settle(self, path: str, payload: dict, auth: dict) -> str:
        if self.mode == "live":
            job = {"token": USDT_CELO, "authorization": auth,
                   "signature": payload["payload"]["signature"]}
            proc = subprocess.run(
                ["node", os.path.join(self.chain_dir, "settle.mjs")],
                input=json.dumps(job), capture_output=True, text=True, timeout=120)
            if proc.returncode != 0:
                raise RuntimeError(f"settlement failed: {proc.stderr.strip()[:300]}")
            tx_ref = json.loads(proc.stdout.strip().splitlines()[-1])["txHash"]
        else:
            tx_ref = "mock:" + keccak256(
                json.dumps(auth, sort_keys=True).encode()).hex()[:40]
        self.settlements.append({"path": path, "tx_ref": tx_ref, "auth": auth})
        return tx_ref

    def content(self, path: str, query: dict) -> dict:
        if path == "/report":
            return {"report": "Full market report: Celo stablecoin corridor "
                              "volumes, week over week, with counterparty notes. "
                              "(Demo document.)"}
        if path == "/weather":
            city = (query.get("city") or ["kaili"])[0].lower()
            return {"city": city,
                    "brief": _WEATHER.get(city, f"{city}: no station data; regional brief unavailable.")}
        name = (query.get("name") or [""])[0].lower()
        return {"name": name,
                "record": _REGISTRY.get(name, f"{name}: no matching registration found.")}


def make_handler(merchant: Merchant):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # keep stdout clean
            pass

        def _send(self, code: int, obj: dict, headers: dict | None = None):
            body = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            parsed = urlparse(self.path)
            path = parsed.path
            if path not in CATALOG:
                return self._send(404, {"error": "unknown resource"})
            query = parse_qs(parsed.query)
            encoded = self.headers.get("PAYMENT-SIGNATURE") or self.headers.get("X-PAYMENT")
            if not encoded:
                reqs = merchant.requirements(path)
                header = base64.b64encode(json.dumps(reqs).encode()).decode()
                return self._send(402, reqs, {"PAYMENT-REQUIRED": header})
            try:
                payload = json.loads(base64.b64decode(encoded).decode())
                auth = merchant.verify(path, payload)
                tx_ref = merchant.settle(path, payload, auth)
            except Exception as exc:  # bad payment: back to 402 with the reason
                reqs = merchant.requirements(path)
                reqs["error"] = f"payment rejected: {exc}"
                return self._send(402, reqs)
            response = {"transaction": tx_ref, "success": True,
                        "network": "eip155:42220", "payer": auth["from"]}
            header = base64.b64encode(json.dumps(response).encode()).decode()
            return self._send(200, merchant.content(path, query),
                              {"PAYMENT-RESPONSE": header})

    return Handler


def serve(port: int, pay_to: str, mode: str, chain_dir: str) -> None:
    merchant = Merchant(pay_to, mode=mode, chain_dir=chain_dir)
    server = HTTPServer(("127.0.0.1", port), make_handler(merchant))
    print(f"merchant on 127.0.0.1:{port} payTo={pay_to} mode={mode}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8402)
    ap.add_argument("--pay-to", required=True)
    ap.add_argument("--mode", choices=["mock", "live"], default="mock")
    ap.add_argument("--chain-dir", default="")
    args = ap.parse_args()
    serve(args.port, args.pay_to, args.mode, args.chain_dir)
