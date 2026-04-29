# Architecture & Threat Model

This document describes how the simulated POC maps to the real iExec production stack, what the trust boundaries are, and what an attacker would need to compromise to break each guarantee.

---

## 1. The roles

Three parties interact, plus iExec's infrastructure:

- **Data owner** — the hospital. Holds the X-ray. Will not let it leave the building in clear.
- **Requester** — the insurance company (or a doctor, or a research lab). Wants the prediction. Has zero rights to see the X-ray itself.
- **iApp developer** — Predictable. Wrote and published the model. Cannot see the X-ray or the prediction (only the requester gets the result).
- **iExec** — runs the marketplace, the SMS, and the worker network. Cannot see anything the enclave doesn't choose to expose.

The point of confidential computing is that *all four can be mutually distrustful* and the system still produces a verifiable result.

---

## 2. End-to-end flow

```
┌─────────────┐     ┌──────────────┐    ┌─────────────────┐    ┌──────────────┐
│ Data owner  │────▶│ DataProtector│───▶│      IPFS       │    │   iExec      │
│  (Hospital) │     │  (encrypt)   │    │   (ciphertext)  │    │   chain      │
└─────────────┘     └──────────────┘    └─────────────────┘    └──────┬───────┘
                                                                       │
                            ┌──────────────────────────────────────────┘
                            ▼
                    ┌───────────────┐  attestation quote   ┌──────────────┐
                    │ iExec worker  │─────────────────────▶│      SMS     │
                    │  (TEE host)   │   wrapped key resp.  │  (key store) │
                    └──────┬────────┘◀─────────────────────└──────────────┘
                           │
                           ▼
                    ┌───────────────┐
                    │   Enclave     │
                    │   (SGX/TDX)   │
                    │ ┌───────────┐ │
                    │ │ decrypted │ │
                    │ │  X-ray    │ │
                    │ │     │     │ │
                    │ │     ▼     │ │
                    │ │   model   │ │
                    │ │     │     │ │
                    │ │     ▼     │ │
                    │ │  result   │ │
                    │ └───────────┘ │
                    └───────┬───────┘
                            │ encrypted result
                            ▼
                    ┌───────────────┐
                    │  Requester    │
                    │ (Insurance)   │
                    └───────────────┘
```

### Step-by-step

**1. Encrypt.** The hospital runs `DataProtector.protect(xray_bytes)` locally. AES-256-GCM with a fresh per-dataset key. The key is sealed for the target enclave's MRENCLAVE — the cryptographic measurement of the iApp docker image plus the Scone/Gramine base layer. In the POC the sealing is mocked; in production it goes to iExec's SMS over a TLS channel terminated inside the SMS.

**2. Publish.** The ciphertext is pinned to IPFS. A dataset NFT is minted on the iExec chain that points to the IPFS CID and the schema. The schema is the only thing the world sees about the data ("this is a chest-xray PNG").

**3. Authorise.** The hospital signs a `datasetorder` that grants a specific iApp address (identified by its build hash) permission to use this dataset for a specific requester wallet. The order is published on the marketplace.

**4. Match.** The requester signs a matching `requestorder` and pays the (tiny) RLC fee. The marketplace pairs the orders into a deal.

**5. Schedule.** The iExec scheduler picks an available worker. The worker pulls the iApp docker image and the dataset ciphertext.

**6. Attest.** The worker boots the enclave. The enclave generates an attestation quote (Intel-signed for SGX, TDX-signed for TDX). The quote includes the MRENCLAVE.

**7. Unseal.** The enclave sends the quote to the SMS. The SMS verifies the quote against Intel PCS (or the TDX equivalent) and against the expected MRENCLAVE for the iApp registered at deal time. If both check out, the SMS releases the dataset key over a TLS channel that terminates *inside* the enclave.

**8. Decrypt + run.** Inside the enclave: AES-GCM decrypt the X-ray, run the model, build the result. None of this is visible to the worker host — enclave memory is encrypted at the memory controller level (SGX EPC) or page-table-isolated (TDX).

**9. Return.** The enclave encrypts the result for the requester (using their public key, typically registered with the SMS), writes `result.json` to `IEXEC_OUT`, and writes `computed.json` with the deterministic output path that iExec consensus uses to verify worker honesty.

**10. Settle.** Multiple workers may run the same task (trust > 0 in `iexec.json`); they reach consensus on the result hash. The requester downloads the encrypted result and decrypts locally.

---

## 3. Trust boundaries

| Component                | Inside trust boundary?                  |
|--------------------------|------------------------------------------|
| Hospital workstation     | Yes — root-of-trust for the X-ray.       |
| Hospital → IPFS upload   | No — only ciphertext crosses.            |
| IPFS pinning service     | No — sees ciphertext only.               |
| iExec chain / scheduler  | No — sees orders + addresses + metadata. |
| Worker host OS           | No — sees ciphertext + opaque enclave.   |
| **TEE enclave**          | **Yes — sees cleartext, model, result.** |
| iExec SMS                | Partial — sees keys but only releases to attested enclaves. |
| Requester workstation    | Yes — receives the encrypted result and decrypts locally. |

The only place the X-ray exists in cleartext outside the hospital is the enclave, and the enclave's code is the iApp the hospital authorised — same docker image, same MRENCLAVE.

---

## 4. Threat model

What an attacker would have to do to compromise each guarantee.

### Confidentiality of the X-ray

**Goal**: read the patient's X-ray.

**Required attack**: either (a) pre-encryption compromise of the hospital workstation (out of scope — same threat as any local handling), (b) hardware side-channel on the TEE (e.g. SGAxe, ÆPIC Leak — patched by Intel as discovered, ongoing arms race), or (c) a measurement collision so the SMS releases the key to a malicious enclave that *looks* like the iApp. (c) reduces to breaking SHA-256 of the build, which we treat as infeasible.

**Not sufficient**: rooting the worker host, breaching iExec, breaching IPFS, MITMing the network, social-engineering an iExec employee.

### Integrity of the prediction

**Goal**: cause the requester to receive a different prediction than the model would actually produce.

**Required attack**: same enclave compromise as above, OR break the iApp build pipeline (substitute a different model). The latter is detectable: the MRENCLAVE changes, the SMS refuses to release keys, the deal halts.

### Confidentiality of the model

By default the model weights ship in the docker image and are visible to anyone who pulls the image. If the iApp developer wants to keep the weights private, the same DataProtector pattern applies *to the weights*: ship the docker image with encrypted weights, register them as an iApp-owned dataset, and have the iApp pull and decrypt them in the enclave at boot. This is supported but not implemented in the POC — see `docs/architecture.md#future-work`.

### Privacy of the requester's identity

The requester's wallet is on-chain and their participation in the deal is public. If that's a problem, requester wallets can be ephemeral and the dataset order can grant access to a hash commitment rather than a wallet address — beyond the scope of this POC but worth flagging when discussing with privacy-sensitive customers.

---

## 5. Where the POC mocks the real flow

| Mocked                          | What's mocked                                | What it would take to un-mock           |
|---------------------------------|----------------------------------------------|------------------------------------------|
| SGX attestation                 | Replaced with HMAC + fixed MRENCLAVE         | Build with `sconectl` or Gramine, run on SGX/TDX hardware, point at iExec SMS |
| IPFS upload                     | Local files in `protected_data/`             | `@iexec/dataprotector` SDK call           |
| On-chain dataset NFT            | JSON registry                                | `iexec dataset deploy`                   |
| Marketplace order matching      | Direct grant in `grant_access()`             | `iexec order sign` + `iexec order publish` + scheduler |
| Result encryption for requester | Skipped — result returned in clear           | Wrap in libsodium box for requester pubkey |

None of these involve rewriting the iApp itself. The iApp signature `(cleartext: bytes, params: dict) -> dict` and the docker entrypoint `python -m src.iapp` are production-ready.

---

## 6. Future work

- **Encrypted model weights** — apply DataProtector to the .pt file so even the docker image leak doesn't reveal the trained model.
- **Multi-party datasets** — N hospitals contribute X-rays to a shared private training set; a fine-tuning iApp runs in TEE.
- **Zero-knowledge proof of model fairness** — combine TEE inference with a ZK proof that the model satisfies a fairness property on the encrypted input distribution.
- **Federated agentic workflows** — agents that orchestrate multiple TEE-bound iApps and produce auditable, encrypted traces.
