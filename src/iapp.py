"""The iApp entrypoint — what runs *inside* the TEE.

When iExec deploys this app, the docker image's CMD points to `iapp:main`.
The TEE Framework injects:
  - IEXEC_IN  : path containing the decrypted dataset (a chest X-ray PNG)
  - IEXEC_OUT : path where the deterministic output must be written
  - IEXEC_DATASET_FILENAME, IEXEC_REQUESTER_SECRET_*, etc.

For the simulated runtime in `tee_runtime.py`, the iApp is exposed as a
plain Python callable with signature `(cleartext: bytes, params: dict) -> dict`.
That signature is faithful: the `cleartext` is what the enclave produces
after decrypting the dataset; the `params` dict carries non-sensitive
arguments the requester sent in the iExec deal.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from .model import load_model, predict


# Lazy-loaded singleton — the model is loaded once per enclave boot.
_MODEL = None


def _get_model():
    global _MODEL
    if _MODEL is None:
        weights_path = os.environ.get("IEXEC_APP_WEIGHTS", "/app/weights/pneumonia.pt")
        _MODEL = load_model(weights_path if Path(weights_path).exists() else None)
    return _MODEL


def app(cleartext: bytes, params: dict) -> dict:
    """The simulator-facing entrypoint.

    `cleartext` is the decrypted X-ray image bytes. `params` may contain a
    `threshold` override.
    """
    model = _get_model()
    result = predict(model, cleartext)

    threshold = params.get("threshold", 0.5)
    flagged = result["probabilities"]["PNEUMONIA"] >= threshold
    result["flagged_for_review"] = flagged
    result["threshold_used"] = threshold
    return result


def main() -> None:
    """The docker-facing entrypoint.

    Mirrors the iExec dev-tooling convention: read from $IEXEC_IN, write to
    $IEXEC_OUT/result.json + computed.json (the latter is required by the
    iExec consensus mechanism).
    """
    iexec_in = Path(os.environ.get("IEXEC_IN", "/iexec_in"))
    iexec_out = Path(os.environ.get("IEXEC_OUT", "/iexec_out"))
    iexec_out.mkdir(parents=True, exist_ok=True)

    dataset_filename = os.environ.get("IEXEC_DATASET_FILENAME", "xray.png")
    image_bytes = (iexec_in / dataset_filename).read_bytes()

    params_str = os.environ.get("IEXEC_APP_PARAMS", "{}")
    params = json.loads(params_str)

    result = app(image_bytes, params)

    (iexec_out / "result.json").write_text(json.dumps(result, indent=2))

    # iExec requires a "computed.json" with the deterministic output path.
    (iexec_out / "computed.json").write_text(
        json.dumps({"deterministic-output-path": "/iexec_out/result.json"})
    )


if __name__ == "__main__":
    main()
