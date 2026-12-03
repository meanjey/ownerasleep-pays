"""x402 buyer client: pay-per-request over HTTP 402, settled on Celo.

Implements the `exact` scheme with EIP-3009 `transferWithAuthorization`
(the scheme the Celo facilitator settles for USDC / USDt / USAt):

1. GET the resource. A 402 answer carries payment requirements — in the
   `PAYMENT-REQUIRED` header (x402 v2) or the JSON body (v1).
2. `quote()` parses those requirements so the caller can run them past the
   cage *before* anything is signed.
3. `pay()` builds the EIP-3009 authorization, has the signer sign it
   (EIP-712), and retries the request with the `PAYMENT-SIGNATURE` header
   (plus the v1 `X-PAYMENT` header for older servers). The resource server
   settles through a facilitator and answers 200 with the paid content and,
   normally, a `PAYMENT-RESPONSE` header naming the settlement transaction.

The client never decides *whether* to pay — that is the cage's job.
"""

from __future__ import annotations

import base64
import json
import secrets
import time
import urllib.request
import urllib.error

CELO_CHAIN_ID = 42220
CELO_NETWORK = "eip155:42220"

TRANSFER_WITH_AUTHORIZATION_TYPES = {
    "TransferWithAuthorization": [
        {"name": "from", "type": "address"},
        {"name": "to", "type": "address"},
        {"name": "value", "type": "uint256"},
        {"name": "validAfter", "type": "uint256"},
        {"name": "validBefore", "type": "uint256"},
        {"name": "nonce", "type": "bytes32"},
    ]
}


class X402Error(Exception):
    pass


def _request(url: str, headers: dict | None = None):
    req = urllib.request.Request(url, headers=headers or {}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, dict(resp.headers), resp.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


def _b64_json(raw: str) -> dict:
    return json.loads(base64.b64decode(raw).decode("utf-8"))


def parse_requirements(status: int, headers: dict, body: bytes) -> dict | None:
    """Extract the x402 payment requirements from a 402 response, if any."""
    if status != 402:
        return None
    header = headers.get("Payment-Required") or headers.get("PAYMENT-REQUIRED")
    if header:
        try:
            return _b64_json(header)
        except Exception:
            pass
    try:
        data = json.loads(body.decode("utf-8"))
        if "accepts" in data:
            return data
    except Exception:
        pass
    return None


def choose_accept(requirements: dict, *, token_symbols: list[str]) -> dict:
    """Pick the first `exact` offer on Celo mainnet in a token we hold."""
    for offer in requirements.get("accepts", []):
        if offer.get("scheme") != "exact":
            continue
        if offer.get("network") not in (CELO_NETWORK, "celo", str(CELO_CHAIN_ID)):
            continue
        extra = offer.get("extra") or {}
        if extra.get("name") and token_symbols and \
                _symbol_for(extra.get("name")) not in token_symbols:
            continue
        return offer
    raise X402Error("no acceptable payment offer (need exact scheme on Celo)")


def _symbol_for(eip712_name: str) -> str:
    return {"Tether USD": "USDT", "USDC": "USDC", "Tether America USD": "USAT"}.get(
        eip712_name, eip712_name)


def quote(url: str) -> tuple[dict | None, bytes]:
    """First touch: returns (requirements, body). requirements None = free."""
    status, headers, body = _request(url)
    if status == 200:
        return None, body
    requirements = parse_requirements(status, headers, body)
    if requirements is None:
        raise X402Error(f"unexpected status {status} from {url}")
    return requirements, body


def pay(url: str, requirements: dict, offer: dict, signer) -> dict:
    """Sign an EIP-3009 authorization and retry the request with it.

    Returns {status, body, tx_ref, authorization}. The caller commits the
    spend to the cage only after a 200 comes back.
    """
    extra = offer.get("extra") or {}
    amount = int(offer["maxAmountRequired"] if "maxAmountRequired" in offer
                 else offer.get("amount", 0))
    now = int(time.time())
    authorization = {
        "from": signer.address,
        "to": offer["payTo"],
        "value": amount,
        "validAfter": now - 60,
        "validBefore": now + 3600,
        "nonce": "0x" + secrets.token_bytes(32).hex(),
    }
    domain = {
        "name": extra.get("name"),
        "version": extra.get("version", "1"),
        "chainId": CELO_CHAIN_ID,
        "verifyingContract": offer["asset"],
    }
    signature = signer.sign_typed_data(
        domain, "TransferWithAuthorization",
        TRANSFER_WITH_AUTHORIZATION_TYPES, authorization)
    payload = {
        "x402Version": int(requirements.get("x402Version", 2)),
        "scheme": offer.get("scheme", "exact"),
        "network": offer.get("network", CELO_NETWORK),
        "payload": {"signature": signature, "authorization": authorization},
    }
    encoded = base64.b64encode(json.dumps(payload).encode("utf-8")).decode("ascii")
    status, headers, body = _request(url, {
        "PAYMENT-SIGNATURE": encoded,
        "X-PAYMENT": encoded,
    })
    tx_ref = None
    response_header = headers.get("Payment-Response") or headers.get("PAYMENT-RESPONSE")
    if response_header:
        try:
            tx_ref = _b64_json(response_header).get("transaction")
        except Exception:
            tx_ref = None
    return {"status": status, "body": body, "tx_ref": tx_ref,
            "authorization": authorization, "amount": amount}
