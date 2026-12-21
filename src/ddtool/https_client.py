"""HTTPS trust settings shared by the updater and optional components."""
import os
from pathlib import Path
import ssl
import sys


def download_context() -> ssl.SSLContext | None:
    if sys.platform != "darwin":
        return None  # Keep urllib's platform defaults.
    context = ssl.create_default_context()
    # Python.org's OpenSSL looks under /Library/Frameworks/Python.framework,
    # which is usually absent on machines running our PyInstaller bundle.
    system_bundle = Path("/etc/ssl/cert.pem")
    if not (os.getenv("SSL_CERT_FILE") or os.getenv("SSL_CERT_DIR")) and system_bundle.is_file():
        context.load_verify_locations(cafile=str(system_bundle))
    context.set_alpn_protocols(["http/1.1"])
    return context
