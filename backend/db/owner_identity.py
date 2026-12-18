"""Derive a stable repository owner from Streamlit's verified OIDC identity."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from collections.abc import Mapping


class InvalidIdentity(ValueError):
    pass


def oidc_owner_token(claims: Mapping, secret: str, now: float | None = None) -> str:
    """Use verified issuer + subject, never email or a browser supplied session ID.

    The caller must pass claims from Streamlit's `st.user` after `st.login`, not
    arbitrary headers or query parameters. The application secret must be stable.
    """
    issuer, subject, expiry = claims.get("iss"), claims.get("sub"), claims.get("exp")
    if not isinstance(issuer, str) or not issuer.startswith("https://") or not issuer.strip():
        raise InvalidIdentity("Missing OIDC issuer")
    if not isinstance(subject, str) or not subject.strip():
        raise InvalidIdentity("Missing OIDC subject")
    if isinstance(expiry, bool) or not isinstance(expiry, (int, float)) or expiry <= (time.time() if now is None else now):
        raise InvalidIdentity("OIDC identity has expired")
    if not isinstance(secret, str) or len(secret.encode("utf-8")) < 32:
        raise InvalidIdentity("Owner derivation secret is unavailable")
    identity = json.dumps(["techcare-oidc-v1", issuer, subject], separators=(",", ":"), ensure_ascii=False)
    digest = hmac.new(secret.encode("utf-8"), identity.encode("utf-8"), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
