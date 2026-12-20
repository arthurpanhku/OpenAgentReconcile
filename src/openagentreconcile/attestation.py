"""in-toto/DSSE attestation support for reconciliation evidence."""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
from dataclasses import dataclass
from typing import Any, Mapping

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)
import rfc8785

from .model import (
    EVIDENCE_SCHEMA_VERSION,
    Approval,
    Dispatch,
    Evidence,
    Outcome,
    ValidationError,
)
from .reconcile import reconcile


DSSE_PAYLOAD_TYPE = "application/vnd.in-toto+json"
IN_TOTO_STATEMENT_TYPE = "https://in-toto.io/Statement/v1"
RECONCILIATION_PREDICATE_TYPE = (
    "https://openagentreconcile.dev/attestation/reconciliation/v1alpha1"
)
SIGNED_EVIDENCE_FORMAT = "in-toto-dsse"


class AttestationError(ValueError):
    """Raised when an attestation cannot be created or verified."""


@dataclass(frozen=True)
class VerificationResult:
    key_id: str
    evidence_digest: str
    verdict: str

    def to_dict(self) -> dict[str, str]:
        return {
            "signature_status": "verified",
            "key_id": self.key_id,
            "evidence_digest": self.evidence_digest,
            "predicate_type": RECONCILIATION_PREDICATE_TYPE,
            "verdict": self.verdict,
        }


def canonical_json(value: Any) -> bytes:
    """Serialize JSON with RFC 8785 JCS for digests and signed payloads."""

    try:
        return rfc8785.dumps(value)
    except (rfc8785.CanonicalizationError, TypeError, ValueError) as exc:
        raise AttestationError("evidence contains a value that cannot be signed") from exc


def _pae(payload_type: str, payload: bytes) -> bytes:
    """Build DSSE Pre-Authentication Encoding bytes."""

    payload_type_bytes = payload_type.encode("utf-8")
    return b" ".join(
        (
            b"DSSEv1",
            str(len(payload_type_bytes)).encode("ascii"),
            payload_type_bytes,
            str(len(payload)).encode("ascii"),
            payload,
        )
    )


def _public_key_id(public_key: Ed25519PublicKey) -> str:
    raw_key = public_key.public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    return f"sha256:{hashlib.sha256(raw_key).hexdigest()}"


def generate_key_pair() -> tuple[bytes, bytes]:
    """Generate an Ed25519 private/public PEM key pair."""

    private_key = Ed25519PrivateKey.generate()
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    public_pem = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return private_pem, public_pem


def _load_private_key(pem: bytes) -> Ed25519PrivateKey:
    try:
        key = serialization.load_pem_private_key(pem, password=None)
    except (TypeError, ValueError) as exc:
        raise AttestationError("signing key is not a valid unencrypted PEM key") from exc
    if not isinstance(key, Ed25519PrivateKey):
        raise AttestationError("signing key must be an Ed25519 private key")
    return key


def _load_public_key(pem: bytes) -> Ed25519PublicKey:
    try:
        key = serialization.load_pem_public_key(pem)
    except (TypeError, ValueError) as exc:
        raise AttestationError("verification key is not a valid PEM public key") from exc
    if not isinstance(key, Ed25519PublicKey):
        raise AttestationError("verification key must be an Ed25519 public key")
    return key


def _subject_name(evidence: Mapping[str, Any]) -> str:
    approval = evidence.get("approval")
    dispatch = evidence.get("dispatch")
    if not isinstance(approval, Mapping) or not isinstance(dispatch, Mapping):
        raise AttestationError("evidence is missing approval or dispatch")
    approval_id = approval.get("approval_id")
    dispatch_id = dispatch.get("dispatch_id")
    if not isinstance(approval_id, str) or not isinstance(dispatch_id, str):
        raise AttestationError("evidence is missing approval_id or dispatch_id")
    return f"oar-evidence:{approval_id}:{dispatch_id}"


def create_statement(evidence: Evidence) -> dict[str, Any]:
    """Wrap evidence in an in-toto Statement v1 predicate."""

    predicate = evidence.to_dict()
    predicate["evidence_format"] = SIGNED_EVIDENCE_FORMAT
    digest = hashlib.sha256(canonical_json(predicate)).hexdigest()
    return {
        "_type": IN_TOTO_STATEMENT_TYPE,
        "subject": [
            {
                "name": _subject_name(predicate),
                "digest": {"sha256": digest},
            }
        ],
        "predicateType": RECONCILIATION_PREDICATE_TYPE,
        "predicate": predicate,
    }


def sign_evidence(evidence: Evidence, private_key_pem: bytes) -> dict[str, Any]:
    """Sign reconciliation evidence as an in-toto DSSE envelope."""

    private_key = _load_private_key(private_key_pem)
    public_key = private_key.public_key()
    payload = canonical_json(create_statement(evidence))
    signature = private_key.sign(_pae(DSSE_PAYLOAD_TYPE, payload))
    return {
        "payloadType": DSSE_PAYLOAD_TYPE,
        "payload": base64.b64encode(payload).decode("ascii"),
        "signatures": [
            {
                "keyid": _public_key_id(public_key),
                "sig": base64.b64encode(signature).decode("ascii"),
            }
        ],
    }


def _decode_base64(value: Any, path: str) -> bytes:
    if not isinstance(value, str) or not value:
        raise AttestationError(f"{path} must be a non-empty base64 string")
    try:
        return base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise AttestationError(f"{path} is not valid base64") from exc


def _validate_statement(statement: Any) -> tuple[Mapping[str, Any], str]:
    if not isinstance(statement, Mapping):
        raise AttestationError("DSSE payload must be an in-toto Statement object")
    if statement.get("_type") != IN_TOTO_STATEMENT_TYPE:
        raise AttestationError("unsupported in-toto statement type")
    if statement.get("predicateType") != RECONCILIATION_PREDICATE_TYPE:
        raise AttestationError("unsupported in-toto predicate type")

    predicate = statement.get("predicate")
    if not isinstance(predicate, Mapping):
        raise AttestationError("statement predicate must be an object")
    if predicate.get("schema_version") != EVIDENCE_SCHEMA_VERSION:
        raise AttestationError("unsupported reconciliation evidence schema")
    if predicate.get("evidence_format") != SIGNED_EVIDENCE_FORMAT:
        raise AttestationError("predicate is not marked as signed DSSE evidence")
    verdict = predicate.get("verdict")
    if not isinstance(verdict, str) or not verdict:
        raise AttestationError("predicate verdict must be a non-empty string")

    subjects = statement.get("subject")
    if not isinstance(subjects, list) or len(subjects) != 1:
        raise AttestationError("statement must contain exactly one evidence subject")
    subject = subjects[0]
    if not isinstance(subject, Mapping):
        raise AttestationError("statement subject must be an object")
    if subject.get("name") != _subject_name(predicate):
        raise AttestationError("statement subject does not identify the predicate evidence")
    digest = subject.get("digest")
    if not isinstance(digest, Mapping):
        raise AttestationError("statement subject digest must be an object")
    expected_digest = hashlib.sha256(canonical_json(predicate)).hexdigest()
    if digest.get("sha256") != expected_digest:
        raise AttestationError("statement subject digest does not match the evidence")
    _verify_reconciliation(predicate)
    return predicate, expected_digest


def _verify_reconciliation(predicate: Mapping[str, Any]) -> None:
    """Replay reconciliation and require an exact signed result."""

    try:
        approval = Approval.from_dict(predicate.get("approval"))
        dispatch = Dispatch.from_dict(predicate.get("dispatch"))
        outcome_value = predicate.get("outcome")
        outcome = Outcome.from_dict(outcome_value) if outcome_value is not None else None
        expected = reconcile(approval, dispatch, outcome).to_dict()
    except ValidationError as exc:
        raise AttestationError(f"signed evidence contains invalid input: {exc}") from exc
    expected["evidence_format"] = SIGNED_EVIDENCE_FORMAT
    if canonical_json(expected) != canonical_json(predicate):
        raise AttestationError(
            "signed evidence does not match deterministic reconciliation"
        )


def verify_envelope(
    envelope: Any,
    public_key_pem: bytes,
) -> VerificationResult:
    """Verify an in-toto DSSE envelope and its evidence binding."""

    if not isinstance(envelope, Mapping):
        raise AttestationError("attestation envelope must be an object")
    payload_type = envelope.get("payloadType")
    if payload_type != DSSE_PAYLOAD_TYPE:
        raise AttestationError(f"payloadType must be {DSSE_PAYLOAD_TYPE!r}")
    payload = _decode_base64(envelope.get("payload"), "payload")
    signatures = envelope.get("signatures")
    if not isinstance(signatures, list) or not signatures:
        raise AttestationError("signatures must contain at least one signature")

    public_key = _load_public_key(public_key_pem)
    key_id = _public_key_id(public_key)
    matching_signature = next(
        (
            signature
            for signature in signatures
            if isinstance(signature, Mapping) and signature.get("keyid") == key_id
        ),
        None,
    )
    if matching_signature is None:
        raise AttestationError(f"no signature matches verification key {key_id}")
    signature_bytes = _decode_base64(matching_signature.get("sig"), "signatures[].sig")
    try:
        public_key.verify(signature_bytes, _pae(payload_type, payload))
    except InvalidSignature as exc:
        raise AttestationError("Ed25519 signature verification failed") from exc

    try:
        statement = json.loads(payload)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AttestationError("verified DSSE payload is not valid JSON") from exc
    predicate, evidence_digest = _validate_statement(statement)
    return VerificationResult(
        key_id=key_id,
        evidence_digest=evidence_digest,
        verdict=str(predicate["verdict"]),
    )
