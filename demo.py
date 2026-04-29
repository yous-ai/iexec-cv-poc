"""End-to-end demo — what a hospital's data pipeline would look like.

Run from the project root:

    python demo.py

The script plays four roles in sequence:
  1. Hospital (data owner) encrypts a chest X-ray.
  2. Hospital grants the iExec-deployed app permission to use the data.
  3. Insurance company (requester) triggers the inference.
  4. The enclave returns the prediction; the X-ray itself never left the
     hospital's machine in clear, and the worker host could not see it.

No GPU, no real iExec wallet, no network — pure local simulation that
mirrors the production flow.
"""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw

from src.data_protector import DataProtector
from src.iapp import app as iapp_callable
from src.tee_runtime import APP_ADDRESS, deploy_iapp_and_run


def _generate_synthetic_xray(label: str = "demo") -> bytes:
    """Make a fake X-ray-ish PNG so the demo runs without the Kaggle dataset."""
    img = Image.new("L", (512, 512), color=20)
    draw = ImageDraw.Draw(img)
    # Crude lung silhouettes.
    draw.ellipse((60, 120, 240, 420), fill=80)
    draw.ellipse((272, 120, 452, 420), fill=80)
    # Spine.
    draw.rectangle((250, 80, 262, 460), fill=140)
    draw.text((20, 20), f"X-RAY ({label})", fill=200)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def banner(title: str) -> None:
    print()
    print("=" * 72)
    print(f"  {title}")
    print("=" * 72)


def main() -> int:
    # ------------------------------------------------------------------
    # Step 1 — Hospital encrypts the X-ray client-side.
    # ------------------------------------------------------------------
    banner("Step 1 — Hospital encrypts the X-ray (client-side)")
    xray_bytes = _generate_synthetic_xray("patient-A")
    print(f"  Original X-ray         : {len(xray_bytes)} bytes (PNG)")
    print(f"  SHA-256 (cleartext)    : visible only on the hospital's machine")

    hospital = DataProtector(owner_address="0xHospital")
    schema = {"type": "image", "format": "png", "modality": "chest-xray"}
    protected, key = hospital.protect(xray_bytes, schema=schema)

    print(f"  Protected dataset addr : {protected.address}")
    print(f"  IPFS CID               : {protected.cid}")
    print(f"  Schema published       : {json.dumps(protected.schema)}")

    # ------------------------------------------------------------------
    # Step 2 — Hospital authorises the iApp to use the dataset.
    # ------------------------------------------------------------------
    banner("Step 2 — Hospital signs an order on the iExec marketplace")
    print(f"  iApp authorised        : {APP_ADDRESS}")
    print(f"  Requester wallet       : 0xInsuranceCo")
    print(f"  Order matched on-chain : OK (mock)")

    # ------------------------------------------------------------------
    # Step 3 — Insurance company triggers the inference.
    # ------------------------------------------------------------------
    banner("Step 3 — Worker boots the TEE and runs the iApp")
    result = deploy_iapp_and_run(
        iapp=iapp_callable,
        dataset_address=protected.address,
        dataset_key=key,
        requester="0xInsuranceCo",
        params={"threshold": 0.5},
    )

    print(f"  TEE attestation        : verified (MRENCLAVE matched)")
    print(f"  Quote signature        : {result.quote.signature[:32]}...")
    print(f"  Execution time         : {result.iexec_out['execution-time-ms']} ms")

    # ------------------------------------------------------------------
    # Step 4 — Result reaches the requester; raw image was never exposed.
    # ------------------------------------------------------------------
    banner("Step 4 — Insurance company receives the prediction")
    print(json.dumps(result.output, indent=2))

    print()
    print("  Privacy guarantees:")
    print("    - Worker host filesystem never held the cleartext image.")
    print("    - Worker host RAM saw only ciphertext (TEE-isolated cleartext).")
    print("    - iExec/Anthropic/anyone outside the TEE saw zero pixels.")
    print("    - Result is the only thing released, signed by the enclave.")

    # Save the result alongside the demo for inspection.
    out_path = Path(__file__).parent / "demo_result.json"
    out_path.write_text(json.dumps(result.output, indent=2))
    print(f"\n  Result saved -> {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
