"""DataProtector — client-side encryption layer.

This module mimics the behaviour of iExec's DataProtector SDK
(https://protocol.docs.iex.ec/for-developers/dataProtector). In the real
product, data is encrypted client-side, the ciphertext is uploaded to IPFS,
and an on-chain dataset NFT is minted that references the IPFS CID and the
encryption key wrapped for the target TEE.

For this POC we use AES-256-GCM with a freshly generated key per "dataset"
and store the (mock) ciphertext on local disk under ./protected_data/. The
"on-chain" registry is a JSON file that maps a dataset address to its
metadata. The encryption key is the secret that, in production, would be
sealed for a specific TEE measurement (MRENCLAVE) — here it lives in memory
to be passed to the simulated runtime.
"""

from __future__ import annotations

import json
import os
import secrets
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Optional

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


PROTECTED_DIR = Path(__file__).resolve().parent.parent / "protected_data"
PROTECTED_DIR.mkdir(exist_ok=True)
REGISTRY_PATH = PROTECTED_DIR / "registry.json"


@dataclass
class ProtectedData:
    """Reference to an encrypted dataset, returned to the data owner.

    In production these fields map to:
      - address  -> on-chain dataset NFT address
      - cid      -> IPFS CID of the ciphertext
      - schema   -> Pydantic-style schema published with the dataset
      - owner    -> wallet address of the data owner
    """

    address: str
    cid: str
    schema: dict
    owner: str

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2)


class DataProtector:
    """Client-side encryption — runs on the data owner's machine."""

    def __init__(self, owner_address: str = "0xDataOwner"):
        self.owner = owner_address

    @staticmethod
    def _load_registry() -> dict:
        if not REGISTRY_PATH.exists():
            return {}
        return json.loads(REGISTRY_PATH.read_text())

    @staticmethod
    def _save_registry(registry: dict) -> None:
        REGISTRY_PATH.write_text(json.dumps(registry, indent=2))

    def protect(self, payload: bytes, schema: Optional[dict] = None) -> tuple[ProtectedData, bytes]:
        """Encrypt a binary payload and register it as a protected dataset.

        Returns the public reference (ProtectedData) and the secret encryption
        key. In production the key never leaves the owner's machine in clear:
        it is sealed for the target TEE's enclave measurement and unsealed
        only inside the enclave at runtime.
        """
        key = AESGCM.generate_key(bit_length=256)
        nonce = secrets.token_bytes(12)
        cipher = AESGCM(key)
        ciphertext = cipher.encrypt(nonce, payload, associated_data=None)

        # Mock IPFS upload — store locally with a content-addressed name.
        cid = "Qm" + secrets.token_hex(22)
        (PROTECTED_DIR / f"{cid}.bin").write_bytes(nonce + ciphertext)

        # Mock on-chain registration.
        address = "0x" + secrets.token_hex(20)
        registry = self._load_registry()
        registry[address] = {
            "cid": cid,
            "schema": schema or {"type": "bytes"},
            "owner": self.owner,
        }
        self._save_registry(registry)

        protected = ProtectedData(
            address=address,
            cid=cid,
            schema=schema or {"type": "bytes"},
            owner=self.owner,
        )
        return protected, key

    @staticmethod
    def fetch_ciphertext(cid: str) -> bytes:
        """Anyone can fetch the ciphertext — only TEEs can decrypt it."""
        path = PROTECTED_DIR / f"{cid}.bin"
        if not path.exists():
            raise FileNotFoundError(f"No protected data with cid={cid}")
        return path.read_bytes()


def grant_access(dataset_address: str, app_address: str, requester: str) -> dict:
    """Mock the on-chain access grant.

    In production, the data owner signs an order that authorises a specific
    iApp (identified by its docker image hash + TEE measurement) to use the
    dataset on behalf of a specific requester wallet. The order is matched
    on iExec's marketplace and the encryption key is delivered to the TEE
    via the Secret Management Service (SMS).
    """
    return {
        "dataset": dataset_address,
        "app": app_address,
        "requester": requester,
        "max_uses": 1,
        "price_RLC": 0,  # Free for this POC
        "status": "granted",
    }
