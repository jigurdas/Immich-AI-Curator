from __future__ import annotations


class ImmichError(Exception):
    """Base exception for Immich adapter failures."""


class ImmichConfigurationError(ImmichError):
    """Raised when required Immich configuration is missing."""


class ImmichAuthenticationError(ImmichError):
    """Raised when the API key is invalid or unauthorized."""


class ImmichNotFoundError(ImmichError):
    """Raised when an asset cannot be found."""


class ImmichTimeoutError(ImmichError):
    """Raised when the Immich API request times out."""
