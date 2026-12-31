"""Shared TLS trust configuration for Amber HTTPS requests."""
from __future__ import annotations

import ssl
import threading
from pathlib import Path
from typing import Optional

import certifi

from . import app_logging

logger = app_logging.get_logger("http")

_context_lock = threading.Lock()
_ssl_context: Optional[ssl.SSLContext] = None


def _build_ssl_context() -> ssl.SSLContext:
    """Merge the platform trust store with certifi without weakening TLS."""
    context = ssl.create_default_context()
    system_ca = context.cert_store_stats().get("x509_ca", 0)
    bundle_path = Path(certifi.where()).resolve()

    try:
        context.load_verify_locations(cafile=str(bundle_path))
    except (OSError, ssl.SSLError):
        logger.exception(
            "Bundled CA load failed; using system trust only bundle=%s system_ca=%s",
            bundle_path,
            system_ca,
        )
    else:
        merged_ca = context.cert_store_stats().get("x509_ca", 0)
        logger.info(
            "TLS trust initialized openssl=%s system_ca=%s merged_ca=%s bundle=%s",
            ssl.OPENSSL_VERSION,
            system_ca,
            merged_ca,
            bundle_path,
        )
    return context


def get_ssl_context() -> ssl.SSLContext:
    global _ssl_context
    with _context_lock:
        if _ssl_context is None:
            _ssl_context = _build_ssl_context()
        return _ssl_context


def _reset_for_tests() -> None:
    global _ssl_context
    with _context_lock:
        _ssl_context = None
