"""Social security numbers at rest: encrypted with yoraito-core's envelope cipher, never stored in clear text.

The data key is 32 random bytes kept in the operating system's keychain (yoraito-core secretstore: macOS Keychain,
Windows Credential Manager, the Secret Service on Linux), created on first use. YORAITO_DATA_KEY (base64 of 32
bytes, core's EnvKeyProvider) takes its place where there is no keychain, such as CI. Without either, saving an SSN
fails rather than storing it in clear text.

A stored SSN is "enc:" followed by the AES-256-GCM envelope (key id, nonce, ciphertext); the cipher binds it to the
purpose "ssn". mask_ssn() gives the form shown in the interface, exports and logs: ***-**-1234.
"""

from __future__ import annotations

import base64
import json
import os

PREFIX = "enc:"
_AAD = b"yoraito-tax ssn"
KEYCHAIN_SERVICE = "yoraito-tax"
KEYCHAIN_ENTRY = "data-key"


class SSNKeyError(RuntimeError):
    pass


class KeychainKeyProvider:
    """The data key from the OS keychain, created there the first time it is needed."""

    key_id = "keychain-v1"

    def __init__(self, store=None):
        if store is None:
            from yoraito_core.secretstore import KeyringSecretStore
            store = KeyringSecretStore(service=KEYCHAIN_SERVICE)
        self.store = store

    def key(self, key_id: str | None = None) -> tuple[str, bytes]:
        raw = self.store.get(KEYCHAIN_ENTRY)
        if raw is None:
            raw = base64.b64encode(os.urandom(32)).decode("ascii")
            self.store.set(KEYCHAIN_ENTRY, raw)
        return self.key_id, base64.b64decode(raw)


def _cipher():
    from yoraito_core.crypto import EnvelopeCipher, EnvKeyProvider
    if os.environ.get("YORAITO_DATA_KEY"):
        return EnvelopeCipher(EnvKeyProvider())
    try:
        return EnvelopeCipher(KeychainKeyProvider())
    except Exception as error:                                   # no keyring backend
        raise SSNKeyError("No key for SSNs: set YORAITO_DATA_KEY (base64 of 32 bytes) or make the OS keychain "
                          f"available ({error})") from error


def is_protected(value) -> bool:
    return isinstance(value, str) and value.startswith(PREFIX)


def protect_ssn(value: str | None) -> str:
    """The SSN encrypted for storage ("" stays ""; an already encrypted value is kept)."""
    if not value or is_protected(value):
        return value or ""
    from yoraito_core.crypto import EnvelopeCipher
    envelope = _cipher().encrypt(str(value).strip().encode("utf-8"), aad=_AAD)
    return PREFIX + EnvelopeCipher.dumps(envelope)


def reveal_ssn(value: str | None) -> str:
    """The SSN in clear, for the IRS form and e-file only. Values stored before encryption come back as they are."""
    if not value:
        return ""
    if not is_protected(value):
        return str(value)
    return _cipher().decrypt(json.loads(value[len(PREFIX):]), aad=_AAD).decode("utf-8")


def mask_ssn(value: str | None) -> str:
    """***-**-1234 from a clear or stored SSN."""
    clear = reveal_ssn(value) if is_protected(value) else (value or "")
    digits = "".join(ch for ch in clear if ch.isdigit())
    return f"***-**-{digits[-4:]}" if len(digits) >= 4 else ""
