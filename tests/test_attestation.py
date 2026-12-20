from __future__ import annotations

import base64
import contextlib
import hashlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from openagentreconcile import Approval, Dispatch, Outcome, reconcile
from openagentreconcile.attestation import (
    AttestationError,
    DSSE_PAYLOAD_TYPE,
    IN_TOTO_STATEMENT_TYPE,
    RECONCILIATION_PREDICATE_TYPE,
    _pae,
    canonical_json,
    generate_key_pair,
    sign_evidence,
    verify_envelope,
)
from openagentreconcile.cli import main


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples" / "github"


def load(name: str) -> dict:
    return json.loads((EXAMPLES / name).read_text(encoding="utf-8"))


class AttestationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.evidence = reconcile(
            Approval.from_dict(load("approval.json")),
            Dispatch.from_dict(load("dispatch.json")),
            Outcome.from_dict(load("outcome.json")),
        )
        self.private_key, self.public_key = generate_key_pair()

    def test_signed_evidence_is_in_toto_dsse(self) -> None:
        envelope = sign_evidence(self.evidence, self.private_key)

        self.assertEqual(DSSE_PAYLOAD_TYPE, envelope["payloadType"])
        statement = json.loads(base64.b64decode(envelope["payload"]))
        self.assertEqual(IN_TOTO_STATEMENT_TYPE, statement["_type"])
        self.assertEqual(RECONCILIATION_PREDICATE_TYPE, statement["predicateType"])
        self.assertEqual("in-toto-dsse", statement["predicate"]["evidence_format"])
        self.assertEqual("verified", statement["predicate"]["verdict"])

        result = verify_envelope(envelope, self.public_key)
        self.assertEqual("verified", result.verdict)
        self.assertTrue(result.key_id.startswith("sha256:"))
        self.assertEqual(64, len(result.evidence_digest))

    def test_tampered_payload_fails_verification(self) -> None:
        envelope = sign_evidence(self.evidence, self.private_key)
        statement = json.loads(base64.b64decode(envelope["payload"]))
        statement["predicate"]["verdict"] = "mismatch"
        envelope["payload"] = base64.b64encode(
            json.dumps(statement, separators=(",", ":"), sort_keys=True).encode()
        ).decode()

        with self.assertRaisesRegex(AttestationError, "signature verification failed"):
            verify_envelope(envelope, self.public_key)

    def test_wrong_public_key_fails_verification(self) -> None:
        envelope = sign_evidence(self.evidence, self.private_key)
        _, wrong_public_key = generate_key_pair()

        with self.assertRaisesRegex(AttestationError, "no signature matches"):
            verify_envelope(envelope, wrong_public_key)

    def test_valid_signature_cannot_override_reconciliation_verdict(self) -> None:
        envelope = sign_evidence(self.evidence, self.private_key)
        statement = json.loads(base64.b64decode(envelope["payload"]))
        statement["predicate"]["verdict"] = "mismatch"
        statement["subject"][0]["digest"]["sha256"] = hashlib.sha256(
            canonical_json(statement["predicate"])
        ).hexdigest()
        payload = canonical_json(statement)
        private_key = serialization.load_pem_private_key(
            self.private_key, password=None
        )
        self.assertIsInstance(private_key, Ed25519PrivateKey)
        signature = private_key.sign(_pae(DSSE_PAYLOAD_TYPE, payload))
        envelope["payload"] = base64.b64encode(payload).decode("ascii")
        envelope["signatures"][0]["sig"] = base64.b64encode(signature).decode("ascii")

        with self.assertRaisesRegex(AttestationError, "deterministic reconciliation"):
            verify_envelope(envelope, self.public_key)

    def test_cli_keygen_sign_and_verify_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            private_key = root / "signing.pem"
            public_key = root / "signing.pub.pem"
            evidence = root / "evidence.dsse.json"

            with contextlib.redirect_stdout(io.StringIO()):
                keygen_exit = main(
                    (
                        "keygen",
                        "--private-key",
                        str(private_key),
                        "--public-key",
                        str(public_key),
                    )
                )
            self.assertEqual(0, keygen_exit)
            self.assertEqual(0o600, os.stat(private_key).st_mode & 0o777)

            reconcile_exit = main(
                (
                    "reconcile",
                    "--approval",
                    str(EXAMPLES / "approval.json"),
                    "--dispatch",
                    str(EXAMPLES / "dispatch.json"),
                    "--outcome",
                    str(EXAMPLES / "outcome.json"),
                    "--signing-key",
                    str(private_key),
                    "--output",
                    str(evidence),
                )
            )
            self.assertEqual(0, reconcile_exit)

            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                verify_exit = main(
                    (
                        "verify",
                        "--evidence",
                        str(evidence),
                        "--public-key",
                        str(public_key),
                    )
                )
            self.assertEqual(0, verify_exit)
            result = json.loads(stdout.getvalue())
            self.assertEqual("verified", result["signature_status"])
            self.assertEqual("verified", result["verdict"])

    def test_keygen_refuses_to_overwrite_existing_key(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            private_key = root / "signing.pem"
            public_key = root / "signing.pub.pem"
            private_key.write_text("keep", encoding="utf-8")

            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                exit_code = main(
                    (
                        "keygen",
                        "--private-key",
                        str(private_key),
                        "--public-key",
                        str(public_key),
                    )
                )
            self.assertEqual(2, exit_code)
            self.assertEqual("keep", private_key.read_text(encoding="utf-8"))
            self.assertFalse(public_key.exists())


if __name__ == "__main__":
    unittest.main()
