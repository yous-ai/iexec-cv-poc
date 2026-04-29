"""TEE runtime simulator.

This module fakes the iExec worker / TEE Framework (Scone or Gramine) that
loads an iApp's docker image, attests its measurement, unseals dataset keys
through the Secret Management Service (SMS), runs the workload, and returns
a signed result.

The simulation is faithful to the real flow at the API level; the actual
attestation and sealing primitives are mocked with HMACs since we do not
have an SGX/TDX-capable host. Anywhere this matters, the docstrings flag
the production behaviour.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .data_protector import DataProtector, grant_access


# A fixed mock "MRENCLAVE" — the cryptographic measurement of the iApp.
# In production this is derived from the docker image + TEE base layer and
# is what proves to the SMS that the code about to run is the one you
# expect. Changing a single line of source changes this hash.
APP_MRENCLAVE = "0x" + hashlib.sha256(b"iexec-cv-poc-v0.1.0").hexdigest()
APP_ADDRESS = "0x" + hashlib.sha256(b"iApp-cv-poc").hexdigest()[:40]


@dataclass
class AttestationQuote:
    """Mock of an SGX/TDX attestation quote.

    A real quote is signed by the CPU's attestation key and verifiable
    against Intel's PCS / a TDX verifier. Anyone — including the data owner
    — can verify it before releasing the encryption key.
    """

    mrenclave: str
    nonce: str
    signature: str

    def verify(self, expected_mrenclave: str) -> bool:
        return self.mrenclave == expected_mrenclave


@dataclass
class TEEResult:
    """Output of a TEE run, signed by the enclave."""

    output: Any
    quote: AttestationQuote
    iexec_out: dict = field(default_factory=dict)


class SecretManagementService:
    """Mock of iExec's SMS.

    Real SMS receives an attestation quote from the enclave, verifies it
    against the expected MRENCLAVE for the matched iApp, and only then
    releases dataset keys / requester secrets to the enclave over a
    TLS channel terminated *inside* the TEE.
    """

    def __init__(self):
        self._sealed_keys: dict[str, bytes] = {}

    def seal_key(self, dataset_address: str, key: bytes) -> None:
        # Production: key is wrapped for the target MRENCLAVE.
        self._sealed_keys[dataset_address] = key

    def request_key(self, dataset_address: str, quote: AttestationQuote) -> bytes:
        if not quote.verify(APP_MRENCLAVE):
            raise PermissionError(
                f"Attestation failed: mrenclave mismatch. "
                f"Got {quote.mrenclave[:18]}..., expected {APP_MRENCLAVE[:18]}..."
            )
        if dataset_address not in self._sealed_keys:
            raise KeyError(f"No sealed key for dataset {dataset_address}")
        return self._sealed_keys[dataset_address]


class TEEEnclave:
    """The simulated enclave — loads an iApp, runs it, returns a signed result."""

    def __init__(self, sms: SecretManagementService):
        self.sms = sms
        self._enclave_signing_key = secrets.token_bytes(32)

    def _attest(self) -> AttestationQuote:
        nonce = secrets.token_hex(16)
        sig = hmac.new(
            self._enclave_signing_key,
            f"{APP_MRENCLAVE}|{nonce}".encode(),
            hashlib.sha256,
        ).hexdigest()
        return AttestationQuote(mrenclave=APP_MRENCLAVE, nonce=nonce, signature=sig)

    def run(
        self,
        iapp: Callable[[bytes, dict], Any],
        dataset_address: str,
        requester: str,
        params: Optional[dict] = None,
    ) -> TEEResult:
        """Execute an iApp inside the simulated enclave.

        Steps mirrored from production:
          1. Generate attestation quote.
          2. Use quote to fetch dataset decryption key from SMS.
          3. Pull ciphertext from IPFS.
          4. Decrypt inside enclave memory.
          5. Run the iApp on the cleartext.
          6. Encrypt the result for the requester (skipped here for clarity).
          7. Return result + quote.
        """
        params = params or {}
        quote = self._attest()

        # 2. Unseal dataset key.
        key = self.sms.request_key(dataset_address, quote)

        # 3. Fetch ciphertext from "IPFS".
        registry = DataProtector._load_registry()
        if dataset_address not in registry:
            raise KeyError(f"Dataset {dataset_address} not registered on-chain")
        cid = registry[dataset_address]["cid"]
        blob = DataProtector.fetch_ciphertext(cid)
        nonce, ciphertext = blob[:12], blob[12:]

        # 4. Decrypt inside the enclave. From here on, cleartext lives only
        #    in enclave memory — host RAM cannot read it.
        cleartext = AESGCM(key).decrypt(nonce, ciphertext, None)

        # 5. Execute the user-supplied iApp.
        t0 = time.time()
        output = iapp(cleartext, params)
        elapsed_ms = int((time.time() - t0) * 1000)

        # 7. Build the iExec deterministic output.
        iexec_out = {
            "deterministic-output-path": "/iexec_out/result.json",
            "callback-data": json.dumps(output) if not isinstance(output, dict) else json.dumps(output),
            "execution-time-ms": elapsed_ms,
            "requester": requester,
            "dataset": dataset_address,
        }
        return TEEResult(output=output, quote=quote, iexec_out=iexec_out)


def deploy_iapp_and_run(
    iapp: Callable[[bytes, dict], Any],
    dataset_address: str,
    dataset_key: bytes,
    requester: str = "0xRequester",
    params: Optional[dict] = None,
) -> TEEResult:
    """Convenience entry point — wires everything for a single inference.

    In production this would be:
      1. `iexec app deploy` (already done, app address is fixed)
      2. `iexec order sign` (data owner authorises the requester)
      3. `iexec order match` (marketplace pairs the orders)
      4. A worker picks up the deal and runs the iApp in TEE.
    """
    sms = SecretManagementService()
    sms.seal_key(dataset_address, dataset_key)

    grant = grant_access(dataset_address, APP_ADDRESS, requester)
    if grant["status"] != "granted":
        raise PermissionError("Access not granted on-chain")

    enclave = TEEEnclave(sms)
    return enclave.run(iapp, dataset_address, requester, params)
