# Privacy-Preserving Computer Vision on iExec

> **POC** — chest X-ray pneumonia detection where the X-ray never leaves the hospital in clear and the inference worker can't see a single pixel.

![demo flow](assets/demo.gif)

This repository is a faithful simulation of running a deep-learning computer-vision iApp inside an **iExec TEE worker**. The X-ray is encrypted client-side with **DataProtector**, an on-chain order grants a specific iApp permission to use the dataset, the worker spins up an enclave, the **Secret Management Service** releases the decryption key only to a correctly-attested enclave, the model runs on the cleartext that lives exclusively in TEE memory, and a signed result is returned to the requester. At no point does the worker host (or iExec, or anyone) see the image.

> See [`docs/architecture-diagram.svg`](docs/architecture-diagram.svg) for the full architecture, and [`docs/architecture.md`](docs/architecture.md) for the threat model.

The code is split into a real-shape iApp (PyTorch CNN, dockerised, iExec-config-ready) and an in-process simulator (`src/tee_runtime.py`) that mimics the enclave / SMS / attestation flow on a regular laptop. The simulator exists so you can run the whole pipeline in a few seconds without an SGX-capable host. The flow it reproduces is the one you'd hit in production.

---

## Why this exists

Confidential computing markets itself almost entirely on DeFi and RWA today. The same primitives unlock huge healthcare and biometric workloads that nobody is building because the AI/ML community and the blockchain/TEE community don't talk to each other. This POC sits exactly at that intersection.

Concrete use cases this pattern unlocks:

- **Medical imaging** — radiology AI for hospitals that won't (or legally can't) send patient data to a cloud.
- **Biometrics** — facial recognition where the embedding is computed in a TEE and the raw face never persists.
- **Document intelligence** — OCR + structured extraction on contracts/invoices for compliance-bound enterprises.
- **Federated AI agents** — agents that touch sensitive data (financial, health, internal docs) with cryptographic guarantees about what they did with it.

iExec already ships the infrastructure. This repo is the missing demo for the AI side of the audience.

---

## What you get

```
iexec-cv-poc/
├── src/
│   ├── data_protector.py    # Client-side AES-256-GCM encryption + on-chain registry mock
│   ├── tee_runtime.py       # Simulated enclave, SMS, attestation flow
│   ├── model.py             # Pneumonia CNN — PyTorch backend + numpy fallback
│   └── iapp.py              # The iApp entrypoint (what runs inside the enclave)
├── tests/
│   └── test_pipeline.py     # End-to-end + attestation-failure tests
├── docker/
│   └── Dockerfile           # TEE-ready image (Scone / Gramine compatible)
├── docs/
│   ├── architecture.md      # Deep-dive on the production flow + threat model
│   ├── architecture-diagram.svg
│   └── architecture-diagram.pdf
├── demo.py                  # One-file end-to-end demo (run me first)
├── iexec.json               # Real-shape iApp config (mrenclave, buyConf, …)
└── requirements.txt
```

---

## Run it

```bash
git clone https://github.com/yous-ai/iexec-cv-poc.git
cd iexec-cv-poc
pip install -r requirements.txt
python demo.py
```

You'll see four steps stream by:

```
Step 1 — Hospital encrypts the X-ray (client-side)
Step 2 — Hospital signs an order on the iExec marketplace
Step 3 — Worker boots the TEE and runs the iApp
Step 4 — Insurance company receives the prediction
```

Tests:

```bash
pytest tests/ -v
```

The repo is configured to run with or without PyTorch installed. Without torch, the iApp falls back to a deterministic numpy classifier so the whole flow still executes — useful for CI and for quickly proving the end-to-end story on any laptop. The PyTorch CNN is the production code path and ships in the docker image.

---

## How it maps to real iExec

| POC component                 | Production equivalent                                              |
|-------------------------------|--------------------------------------------------------------------|
| `DataProtector.protect()`     | `@iexec/dataprotector` SDK + IPFS upload + on-chain dataset NFT    |
| `grant_access()`              | `iexec order sign` + marketplace match                              |
| `APP_MRENCLAVE`               | Cryptographic measurement of the docker image + Scone/Gramine layer |
| `SecretManagementService`     | iExec SMS — releases keys to attested enclaves only                |
| `TEEEnclave.run()`            | iExec worker pulling the iApp + dataset, executing in SGX/TDX      |
| `AttestationQuote`            | Intel SGX / TDX attestation, verifiable against Intel PCS          |
| Local file ciphertext         | IPFS-hosted ciphertext addressed by CID                            |

The iApp signature `(cleartext: bytes, params: dict) -> dict` is exactly the contract your real iApp respects once `IEXEC_IN` and `IEXEC_OUT` are wired up — see `src/iapp.py:main()` for the docker-facing entrypoint that reads from `$IEXEC_IN` and writes the deterministic `result.json` + `computed.json` that iExec consensus expects.

---

## Threat model in one paragraph

The trust boundary is the silicon — Intel SGX/TDX, AMD SEV-SNP, or whatever attestable TEE the worker is running. **Inside** the enclave: the model, the cleartext X-ray, intermediate activations, the prediction. **Outside** the enclave (worker OS, hypervisor, iExec, any operator with root): only ciphertext, the attestation quote, the encrypted result, and metadata. Compromising the enclave requires either (a) a side-channel attack on the hardware itself or (b) a measurement collision on the iApp build — both well outside the threat model of a hospital uploading X-rays. See `docs/architecture.md` for the full picture, including what happens when the model itself is also encrypted (model-confidentiality, harder mode).

---

## Status

This is a POC. It demonstrates the flow and the integration shape. Things that are mocked: SGX attestation (replaced with HMAC), IPFS (replaced with local files), the on-chain marketplace (replaced with a JSON registry). Things that are real: the AES-256-GCM encryption, the iApp I/O contract, the dockerfile, the model architecture, the test suite, and the threat-model reasoning. Replacing the mocks with the real iExec SDK is mechanical — the seams are explicit and documented.

---

## Reach out

Built by [Youssouf](https://github.com/yous-ai) — we do deep learning and computer vision for production. If you're at iExec or another confidential-computing project and you want a working demo of AI×TEE, this is yours to ship as DevRel content. Issues and PRs welcome.

License: MIT.
