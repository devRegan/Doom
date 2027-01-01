"""Secure storage for provider API keys using the operating system credential store."""

from __future__ import annotations


SERVICE_NAME = "Doom"
SUPPORTED_PROVIDERS = {"gemini", "groq", "custom"}


class CredentialStoreError(RuntimeError):
    """Raised when no secure operating-system credential store is available."""


def _get_keyring():
    try:
        import keyring
    except ImportError as exc:
        raise CredentialStoreError(
            "Secure credential storage is unavailable. Install the keyring dependency."
        ) from exc

    backend = keyring.get_keyring()
    if backend.priority < 1:
        raise CredentialStoreError(
            "No secure system credential store is available. On Linux, enable a "
            "Secret Service keyring; on Windows, use Windows Credential Manager."
        )
    return keyring


def get_api_key(provider: str) -> str:
    """Read a provider key from the system credential store."""
    if provider not in SUPPORTED_PROVIDERS:
        raise ValueError(f"Unsupported API provider: {provider}")
    keyring = _get_keyring()
    try:
        return keyring.get_password(SERVICE_NAME, provider) or ""
    except Exception as exc:
        raise CredentialStoreError("Could not read the saved API key securely.") from exc


def save_api_key(provider: str, api_key: str) -> None:
    """Save a provider key in the system credential store."""
    if provider not in SUPPORTED_PROVIDERS:
        raise ValueError(f"Unsupported API provider: {provider}")
    if not api_key.strip():
        raise ValueError("An API key cannot be empty.")
    keyring = _get_keyring()
    try:
        keyring.set_password(SERVICE_NAME, provider, api_key.strip())
    except Exception as exc:
        raise CredentialStoreError("Could not save the API key securely.") from exc


def delete_api_key(provider: str) -> None:
    """Delete a provider key from the system credential store."""
    if provider not in SUPPORTED_PROVIDERS:
        raise ValueError(f"Unsupported API provider: {provider}")
    keyring = _get_keyring()
    try:
        if keyring.get_password(SERVICE_NAME, provider) is not None:
            keyring.delete_password(SERVICE_NAME, provider)
    except Exception as exc:
        raise CredentialStoreError("Could not remove the saved API key securely.") from exc
