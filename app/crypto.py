"""Shared HMAC-SHA256 cryptographic primitives for ArtisanProof."""

import base64
import hashlib
import hmac
from urllib.parse import quote


def _to_bytes(key: str | bytes) -> bytes:
    if isinstance(key, bytes):
        return key
    return key.encode("utf-8")


def derive_tag_key(master_key: str | bytes, tag_uid: str) -> bytes:
    """Derive a per-tag 256-bit key: HMAC-SHA256(MASTER_KEY, tag_uid)."""
    return hmac.new(_to_bytes(master_key), tag_uid.encode("utf-8"), hashlib.sha256).digest()


def compute_signature(tag_key: bytes, tag_id: str, counter: int) -> str:
    """Compute first 16 bytes of HMAC-SHA256(tag_key, tag_id + ':' + counter), base64url-encoded."""
    payload = f"{tag_id}:{counter}".encode("utf-8")
    digest = hmac.new(tag_key, payload, hashlib.sha256).digest()[:16]
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def constant_time_equals(expected: str, provided: str) -> bool:
    """Constant-time string comparison using hmac.compare_digest."""
    return hmac.compare_digest(expected.encode("utf-8"), provided.encode("utf-8"))


def build_scan_url(base_url: str, tag_id: str, counter: int, signature: str) -> str:
    """Format the verification URL encoded into the tag / QR code."""
    clean_base = base_url.rstrip("/")
    return (
        f"{clean_base}/v"
        f"?t={quote(tag_id, safe='')}"
        f"&c={counter}"
        f"&s={quote(signature, safe='')}"
    )
