"""Signing: who holds the pen for EIP-712 payment authorizations.

Two backends, one interface (`address`, `sign_typed_data`):

- ``NodeBridgeSigner`` — the real path. Shells out to `chain/sign-typed.mjs`,
  which unlocks the agent wallet from its keystore *inside the Node process*
  and signs there. The private key never enters this Python process, never
  touches disk again, and is never printed anywhere.
- ``LocalDemoSigner`` — a throwaway key for offline demos and tests. Its
  signatures are cryptographically real (pure-Python secp256k1 + RFC 6979),
  but the account holds no funds; the mock merchant verifies the signature
  exactly the way a chain would, via ecrecover.
"""

from __future__ import annotations

import hashlib
import hmac as hmac_mod
import json
import os
import subprocess

from .keccak import keccak256

# --- secp256k1 ------------------------------------------------------------
_P = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEFFFFFC2F
_N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
_G = (0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798,
      0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8)


def _inv(a: int, m: int) -> int:
    return pow(a, -1, m)


def _add(p1, p2):
    if p1 is None:
        return p2
    if p2 is None:
        return p1
    x1, y1 = p1
    x2, y2 = p2
    if x1 == x2 and (y1 + y2) % _P == 0:
        return None
    if p1 == p2:
        slope = (3 * x1 * x1) * _inv(2 * y1, _P) % _P
    else:
        slope = (y2 - y1) * _inv(x2 - x1, _P) % _P
    x3 = (slope * slope - x1 - x2) % _P
    return (x3, (slope * (x1 - x3) - y1) % _P)


def _mul(k: int, point=_G):
    result = None
    addend = point
    while k:
        if k & 1:
            result = _add(result, addend)
        addend = _add(addend, addend)
        k >>= 1
    return result


def privkey_to_address(privkey: bytes) -> str:
    x, y = _mul(int.from_bytes(privkey, "big"))
    pub = x.to_bytes(32, "big") + y.to_bytes(32, "big")
    return "0x" + keccak256(pub)[-20:].hex()


def _rfc6979_nonce(privkey: bytes, digest: bytes) -> int:
    v = b"\x01" * 32
    k = b"\x00" * 32
    for suffix in (b"\x00", b"\x01"):
        k = hmac_mod.new(k, v + suffix + privkey + digest, hashlib.sha256).digest()
        v = hmac_mod.new(k, v, hashlib.sha256).digest()
    while True:
        v = hmac_mod.new(k, v, hashlib.sha256).digest()
        candidate = int.from_bytes(v, "big")
        if 1 <= candidate < _N:
            return candidate
        k = hmac_mod.new(k, v + b"\x00", hashlib.sha256).digest()
        v = hmac_mod.new(k, v, hashlib.sha256).digest()


def sign_digest(privkey: bytes, digest: bytes) -> bytes:
    """ECDSA-sign a 32-byte digest; returns 65 bytes r||s||v with low-s."""
    z = int.from_bytes(digest, "big")
    d = int.from_bytes(privkey, "big")
    nonce = _rfc6979_nonce(privkey, digest)
    rx, _ = _mul(nonce)
    r = rx % _N
    s = (_inv(nonce, _N) * (z + r * d)) % _N
    rec_id = (rx // _N) * 2 + (0 if (_mul(nonce)[1] % 2 == 0) else 1)
    if s > _N // 2:
        s = _N - s
        rec_id ^= 1
    return r.to_bytes(32, "big") + s.to_bytes(32, "big") + bytes([27 + rec_id])


def recover_address(digest: bytes, signature: bytes) -> str:
    r = int.from_bytes(signature[0:32], "big")
    s = int.from_bytes(signature[32:64], "big")
    v = signature[64]
    rec_id = v - 27
    x = r + (rec_id // 2) * _N
    if x >= _P:
        raise ValueError("invalid recovery id")
    # y from x: y^2 = x^3 + 7 (mod p), p % 4 == 3
    y = pow((pow(x, 3, _P) + 7) % _P, (_P + 1) // 4, _P)
    if y % 2 != rec_id % 2:
        y = _P - y
    point_r = (x, y)
    z = int.from_bytes(digest, "big")
    # Q = r^-1 (s*R - z*G)
    q = _mul(_inv(r, _N), _add(_mul(s, point_r), _mul((-z) % _N)))
    pub = q[0].to_bytes(32, "big") + q[1].to_bytes(32, "big")
    return "0x" + keccak256(pub)[-20:].hex()


# --- EIP-712 ----------------------------------------------------------------

def _encode_value(type_name: str, value) -> bytes:
    if type_name == "address":
        return b"\x00" * 12 + bytes.fromhex(value[2:] if value.startswith("0x") else value)
    if type_name == "uint256":
        return int(value).to_bytes(32, "big")
    if type_name == "bytes32":
        raw = bytes.fromhex(value[2:] if isinstance(value, str) and value.startswith("0x") else value)
        return raw.ljust(32, b"\x00")[:32]
    if type_name == "string":
        return keccak256(value.encode("utf-8"))
    if type_name == "bytes":
        raw = bytes.fromhex(value[2:]) if isinstance(value, str) else value
        return keccak256(raw)
    raise ValueError(f"unsupported EIP-712 type {type_name}")


def _type_hash(primary: str, types: dict) -> bytes:
    fields = ",".join(f"{t['type']} {t['name']}" for t in types[primary])
    return keccak256(f"{primary}({fields})".encode("utf-8"))


def typed_data_digest(domain: dict, primary: str, types: dict, message: dict) -> bytes:
    domain_types = {"EIP712Domain": [
        {"name": "name", "type": "string"},
        {"name": "version", "type": "string"},
        {"name": "chainId", "type": "uint256"},
        {"name": "verifyingContract", "type": "address"},
    ]}
    domain_sep = keccak256(
        _type_hash("EIP712Domain", domain_types)
        + b"".join(_encode_value(t["type"], domain[t["name"]])
                   for t in domain_types["EIP712Domain"] if t["name"] in domain))
    struct_hash = keccak256(
        _type_hash(primary, types)
        + b"".join(_encode_value(t["type"], message[t["name"]]) for t in types[primary]))
    return keccak256(b"\x19\x01" + domain_sep + struct_hash)


# --- signer backends ----------------------------------------------------------

class LocalDemoSigner:
    """Offline demo signer: real signatures, empty account."""

    def __init__(self, privkey_hex: str):
        self._key = bytes.fromhex(privkey_hex[2:] if privkey_hex.startswith("0x") else privkey_hex)
        self.address = privkey_to_address(self._key)

    def sign_typed_data(self, domain: dict, primary: str, types: dict, message: dict) -> str:
        digest = typed_data_digest(domain, primary, types, message)
        return "0x" + sign_digest(self._key, digest).hex()


class NodeBridgeSigner:
    """Real signer: delegates to chain/sign-typed.mjs (keystore unlock there)."""

    def __init__(self, chain_dir: str):
        self.chain_dir = chain_dir
        self.address = self._call({"op": "address"})["address"]

    def _call(self, job: dict) -> dict:
        proc = subprocess.run(
            ["node", os.path.join(self.chain_dir, "sign-typed.mjs")],
            input=json.dumps(job), capture_output=True, text=True, timeout=60)
        if proc.returncode != 0:
            raise RuntimeError(f"signer bridge failed: {proc.stderr.strip()[:400]}")
        return json.loads(proc.stdout.strip().splitlines()[-1])

    def sign_typed_data(self, domain: dict, primary: str, types: dict, message: dict) -> str:
        out = self._call({"op": "sign", "domain": domain, "primaryType": primary,
                          "types": types, "message": message})
        return out["signature"]
