# Privacy-Preserving Computer Vision with iExec: a Working POC

*How to run a deep-learning model on a chest X-ray that nobody — not even the inference operator — can see.*

---

## The problem nobody talks about

The medical AI world has a contradiction baked into its DNA. The models that work — the ones that actually catch a pneumonia or stage a tumor — are trained on millions of patient images. The hospitals that have those images are bound by HIPAA, GDPR, and a hundred local regulations that say, in essence: *this data does not leave this building*. So we end up in a strange place where the best models exist only at the few institutions large enough to host them in-house, and everybody else either ships data to the cloud and prays, or trains worse models on synthetic data, or gives up.

The same shape recurs everywhere private data meets ML inference. Banks want to score a loan with a neural network but can't send customer balances to a third party. Insurers want to price risk on driving footage but can't store the footage. Defense contractors want vision models on satellite imagery the operator isn't cleared to see. The pattern is always: **data is sensitive, model lives somewhere else, the gap between the two is filled with lawyers**.

I'm a CV/deep-learning engineer who ended up — through a 5-minute call I will not soon forget — staring at iExec's documentation. Their pitch lines up almost exactly with what the AI industry needs and isn't building. So I built a POC.

---

## What confidential computing actually does

The short version: modern Intel and AMD CPUs ship a feature called a Trusted Execution Environment, or TEE. SGX, TDX, SEV-SNP — different names for the same idea. You can run a piece of code inside an enclave whose memory is encrypted at the silicon level, and the host operating system, the hypervisor, the cloud provider, and any human with root can't read what's inside. Better yet, the CPU can produce a cryptographic attestation: "this exact binary, hash 0xabc..., is currently running in a real enclave on a real Intel chip". You can verify that attestation before sending the enclave any secrets.

Combine those two and you get something powerful. Encrypt your data, ship the ciphertext anywhere, and only release the key to a process whose attestation says *"yes, the code about to handle this data is the one you reviewed"*. The enclave decrypts, runs, and emits a result. You — the data owner — never have to trust the operator. You only have to trust the silicon and your own review of the code.

This is *not* federated learning, *not* homomorphic encryption, *not* differential privacy. It's a different point in the design space. Cheaper than FHE, faster than ZK, simpler than secure multi-party computation. The catch is that you trust the hardware, which means side-channel research on SGX/TDX is suddenly your problem. For most use cases that's an acceptable trade.

[iExec](https://iex.ec/) has been building production infrastructure on this primitive since 2018. Their stack — DataProtector (client-side encryption + on-chain dataset NFTs), the SMS (Secret Management Service that gates key release on attestation), and a network of TEE workers — is, as far as I can tell, the most mature thing in the space. Their recently launched **Nox Protocol** brings the same primitives to confidential DeFi.

What's missing on their side, when you read their docs as someone from the AI/ML world, is *demos for AI/ML people*. Almost everything is finance-shaped. So this POC fills that gap.

---

## The POC: pneumonia detection on encrypted X-rays

Here's the flow:

1. A hospital takes a chest X-ray. Locally, it encrypts the image with AES-256-GCM, generating a fresh per-image key.
2. The hospital uploads the ciphertext to IPFS and registers a dataset NFT on the iExec chain. The NFT references the IPFS CID and a public schema (`{type: "image", format: "png", modality: "chest-xray"}`). The world can see *what kind* of data this is. Nobody can see the data itself.
3. The hospital signs an order: *"I authorise the iApp at address 0x... — whose docker image hashes to MRENCLAVE 0x... — to run on my dataset for any request signed by wallet 0xInsuranceCo."*
4. The insurance company signs a matching request and pays the iExec fee. The marketplace pairs the orders.
5. A worker picks up the deal. It pulls the iApp docker image and the ciphertext. It boots an enclave. The enclave generates an attestation quote. The quote goes to the SMS. The SMS verifies the MRENCLAVE matches what the dataset was authorised for. Only then does it release the decryption key.
6. Inside the enclave: AES-GCM decrypt, run a ResNet-style CNN, produce `{"prediction": "PNEUMONIA", "confidence": 0.91, ...}`. The enclave encrypts the result for the requester and writes it to `IEXEC_OUT/result.json`.
7. The insurance company downloads the encrypted result, decrypts it locally. Done.

At no point during steps 5–7 did the cleartext X-ray exist outside enclave memory. The worker host saw only ciphertext on disk and opaque enclave pages in RAM. iExec saw only orders, addresses, and metadata.

---

## Show me the code

The repo is open source: **github.com/yous-ai/iexec-cv-poc**.

The most interesting file is `src/tee_runtime.py` — a faithful simulation of the iExec worker / SMS / attestation flow that runs in a few seconds on a regular laptop, no SGX hardware required. The simulator is layered cleanly: an `SMS` class that refuses to release keys to enclaves with the wrong MRENCLAVE, an `Enclave` class that produces attestation quotes and decrypts inside its own memory, and a top-level `deploy_iapp_and_run()` that wires the whole deal.

The iApp itself (`src/iapp.py`) is two functions. One is the simulator-facing entrypoint with signature `(cleartext: bytes, params: dict) -> dict`. The other is the docker-facing entrypoint that reads from `$IEXEC_IN`, writes to `$IEXEC_OUT`, and emits the `computed.json` file iExec consensus expects. Both call into `src/model.py` which holds a compact pneumonia-detection CNN (~1.2M parameters, fits in SGX's EPC limits).

The seven tests in `tests/test_pipeline.py` exercise the full chain: encryption produces ciphertext that doesn't contain the cleartext, attestation with the wrong MRENCLAVE fails, attestation with the right MRENCLAVE releases the key, end-to-end inference returns valid probability distributions, and the iApp's threshold parameter actually changes behaviour.

Pull the repo, `pip install -r requirements.txt`, and run `python demo.py`. You'll see the whole flow play out in console:

```
Step 1 — Hospital encrypts the X-ray (client-side)
  Original X-ray         : 3223 bytes (PNG)
  Protected dataset addr : 0xb2379d068bda17c6c7d9d9957476637389cac194
  IPFS CID               : Qm1ca68dd...
...
Step 4 — Insurance company receives the prediction
  {
    "prediction": "NORMAL",
    "confidence": 0.747,
    "probabilities": { "NORMAL": 0.747, "PNEUMONIA": 0.253 },
    "flagged_for_review": false
  }
```

---

## What this is and what it isn't

**It's** a working demonstration of the integration shape. The iApp signature, the docker image, the `iexec.json` config, the threat model — all production-ready. The path from this repo to a deployed iApp on iExec mainnet is mechanical: replace the simulator's `SMS` mock with the real iExec SMS endpoint, swap the JSON registry for the on-chain marketplace SDK calls, and build the docker image with `sconectl` to get a real attestable MRENCLAVE.

**It isn't** a deployed iApp. I don't have an SGX-capable host handy and I'm not going to pretend the simulator is the real thing. What the simulator does perfectly is *the API shape*: the same code that calls `deploy_iapp_and_run()` in the simulator would call `iexec deal show` against the real chain. The flow is identical; the substrate underneath changes.

**It isn't** clinically validated. The model in this repo is a small CNN with random-then-Kaiming-init weights for the demo, plus a numpy-fallback classifier so the whole pipeline runs without PyTorch installed. The point is to show the privacy machinery, not to ship a regulatory-grade radiology model. Plug your own trained weights into `src/model.py:load_model()` and you're off.

---

## Why this matters beyond medical imaging

The `(cleartext: bytes, params: dict) -> dict` shape is generic. Swap the pneumonia CNN for:

- A **face recognition** model that takes a webcam frame and returns an embedding match — biometric authentication where the operator never sees the face.
- An **OCR + NER** model that takes a contract PDF and returns structured fields — document intelligence on data the AI vendor isn't cleared to see.
- A **video understanding** model that takes a security camera clip and returns event detections — analytics that anonymise by construction.
- A **financial agent** that takes a bank statement and returns risk signals — credit scoring without sending statements to OpenAI.

Every one of those is a real customer asking "can we use AI on our data without giving up control of our data?" The answer, until very recently, was "not really". The answer with iExec + this iApp shape is "yes, here, run it".

---

## Where to go next

If you're at iExec or another confidential-computing project: clone the repo, fork it, ship it as a DevRel demo. The architecture diagram, the threat model, and the test suite are designed to be extracted and re-used. If anything in `docs/architecture.md` is wrong about how iExec actually works, file an issue — I'd rather have it accurate than flattering.

If you're an AI/ML team that's been blocked by data residency or privacy concerns: this is the missing piece. The integration is small. The mental model is "encrypted dataset + iApp deployment + attestation check" — three lines of SDK calls per side. The hard part — building the TEE infrastructure, the attestation verification, the marketplace, the SMS — is already done.

If you're me, three weeks ago, walking into a 30-minute call without preparing: do the work first. Then write the post.

---

*Built by [Youssouf](https://github.com/yous-ai). Repo: github.com/yous-ai/iexec-cv-poc. License: MIT. Issues and PRs welcome.*
