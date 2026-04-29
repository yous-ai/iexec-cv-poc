"""Tests for the end-to-end TEE simulation pipeline."""

from __future__ import annotations

import io

import pytest
from PIL import Image

from src.data_protector import DataProtector
from src.iapp import app as iapp_callable
from src.tee_runtime import (
    APP_MRENCLAVE,
    AttestationQuote,
    SecretManagementService,
    TEEEnclave,
    deploy_iapp_and_run,
)


def _png_bytes(color: int = 80) -> bytes:
    img = Image.new("L", (256, 256), color=color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


# ---------------------------------------------------------------------------
# DataProtector
# ---------------------------------------------------------------------------


def test_protect_returns_address_and_cid():
    dp = DataProtector(owner_address="0xHospital")
    payload = b"some-secret-bytes"
    protected, key = dp.protect(payload)
    assert protected.address.startswith("0x") and len(protected.address) == 42
    assert protected.cid.startswith("Qm")
    assert len(key) == 32  # AES-256


def test_ciphertext_is_not_cleartext():
    dp = DataProtector()
    payload = b"this is sensitive medical data"
    protected, _key = dp.protect(payload)
    blob = DataProtector.fetch_ciphertext(protected.cid)
    assert payload not in blob


# ---------------------------------------------------------------------------
# TEE attestation
# ---------------------------------------------------------------------------


def test_sms_refuses_bad_attestation():
    sms = SecretManagementService()
    sms.seal_key("0xdataset", b"k" * 32)
    bad_quote = AttestationQuote(mrenclave="0xWRONG", nonce="abc", signature="def")
    with pytest.raises(PermissionError, match="Attestation failed"):
        sms.request_key("0xdataset", bad_quote)


def test_sms_releases_key_with_valid_attestation():
    sms = SecretManagementService()
    sms.seal_key("0xdataset", b"k" * 32)
    enclave = TEEEnclave(sms)
    quote = enclave._attest()
    assert quote.mrenclave == APP_MRENCLAVE
    key = sms.request_key("0xdataset", quote)
    assert key == b"k" * 32


# ---------------------------------------------------------------------------
# End-to-end
# ---------------------------------------------------------------------------


def test_end_to_end_returns_prediction():
    dp = DataProtector(owner_address="0xHospital")
    image = _png_bytes()
    protected, key = dp.protect(image, schema={"type": "image", "format": "png"})

    result = deploy_iapp_and_run(
        iapp=iapp_callable,
        dataset_address=protected.address,
        dataset_key=key,
        requester="0xInsuranceCo",
        params={"threshold": 0.5},
    )

    out = result.output
    assert out["prediction"] in {"NORMAL", "PNEUMONIA"}
    assert 0.0 <= out["confidence"] <= 1.0
    probs = out["probabilities"]
    assert abs(probs["NORMAL"] + probs["PNEUMONIA"] - 1.0) < 1e-3
    assert "flagged_for_review" in out


def test_e2e_two_inputs_independent():
    """A second run with a different dataset must work end-to-end."""
    dp = DataProtector()
    p1, k1 = dp.protect(_png_bytes(color=20))
    p2, k2 = dp.protect(_png_bytes(color=200))

    r1 = deploy_iapp_and_run(iapp_callable, p1.address, k1, params={"threshold": 0.5})
    r2 = deploy_iapp_and_run(iapp_callable, p2.address, k2, params={"threshold": 0.5})

    assert r1.output["prediction"] in {"NORMAL", "PNEUMONIA"}
    assert r2.output["prediction"] in {"NORMAL", "PNEUMONIA"}


def test_threshold_flag():
    dp = DataProtector()
    protected, key = dp.protect(_png_bytes())
    # Threshold of 0.0 always flags as suspicious.
    r = deploy_iapp_and_run(
        iapp_callable, protected.address, key, params={"threshold": 0.0}
    )
    assert r.output["flagged_for_review"] is True
    # Threshold of 1.01 never flags.
    r = deploy_iapp_and_run(
        iapp_callable, protected.address, key, params={"threshold": 1.01}
    )
    assert r.output["flagged_for_review"] is False
