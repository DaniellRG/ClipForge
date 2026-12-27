"""CA certificates for HTTPS (update checks, downloads) in Linux builds.

The packaged app carries the OpenSSL of the distro it was built on (Ubuntu), which looks for certificates in
/usr/lib/ssl. Other distros (Arch, Fedora, openSUSE…) keep them elsewhere, so every HTTPS request failed there
and the update check silently found nothing. When OpenSSL's own paths are missing, point it at the distro's bundle.
"""
import os
import ssl
import sys

CANDIDATES = (
    "/etc/ssl/certs/ca-certificates.crt",      # Debian, Ubuntu, Arch, Gentoo
    "/etc/pki/tls/certs/ca-bundle.crt",        # Fedora, RHEL
    "/etc/ssl/ca-bundle.pem",                  # openSUSE
    "/etc/ssl/cert.pem",                       # Arch, Alpine
    "/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem",
)


def ensure_ca_bundle(env=os.environ, linux=sys.platform.startswith("linux"), candidates=CANDIDATES):
    """Set SSL_CERT_FILE to the first existing distro bundle when OpenSSL's defaults point nowhere.
    Returns the bundle chosen, or None when nothing had to change."""
    if not linux or env.get("SSL_CERT_FILE") or env.get("SSL_CERT_DIR"):
        return None
    paths = ssl.get_default_verify_paths()
    if (paths.cafile and os.path.isfile(paths.cafile)) or (paths.capath and os.path.isdir(paths.capath) and os.listdir(paths.capath)):
        return None
    for path in candidates:
        if os.path.isfile(path):
            env["SSL_CERT_FILE"] = path
            return path
    return None
