"""Linux builds carry the OpenSSL of the distro they were built on; other distros keep CA certificates elsewhere."""
import ssl
from app import ssl_certs


def _paths(cafile, capath):
    return ssl.DefaultVerifyPaths(cafile, capath, "SSL_CERT_FILE", cafile, "SSL_CERT_DIR", capath)


def test_points_openssl_at_the_distros_bundle_when_its_own_paths_are_missing(tmp_path, monkeypatch):
    bundle = tmp_path / "ca-certificates.crt"; bundle.write_text("x")
    monkeypatch.delenv("SSL_CERT_FILE", raising=False); monkeypatch.delenv("SSL_CERT_DIR", raising=False)
    monkeypatch.setattr(ssl, "get_default_verify_paths", lambda: _paths(None, None))
    env = {}
    assert ssl_certs.ensure_ca_bundle(env, linux=True, candidates=[str(tmp_path / "missing.pem"), str(bundle)]) == str(bundle)
    assert env["SSL_CERT_FILE"] == str(bundle)


def test_leaves_a_working_setup_alone(tmp_path, monkeypatch):
    own = tmp_path / "cert.pem"; own.write_text("x")
    other = tmp_path / "other.pem"; other.write_text("x")
    monkeypatch.setattr(ssl, "get_default_verify_paths", lambda: _paths(str(own), None))
    env = {}
    assert ssl_certs.ensure_ca_bundle(env, linux=True, candidates=[str(other)]) is None and env == {}


def test_respects_a_bundle_the_user_already_set(tmp_path, monkeypatch):
    monkeypatch.setattr(ssl, "get_default_verify_paths", lambda: _paths(None, None))
    env = {"SSL_CERT_FILE": "/custom.pem"}
    assert ssl_certs.ensure_ca_bundle(env, linux=True, candidates=[str(tmp_path)]) is None and env == {"SSL_CERT_FILE": "/custom.pem"}


def test_does_nothing_off_linux(monkeypatch):
    monkeypatch.setattr(ssl, "get_default_verify_paths", lambda: _paths(None, None))
    env = {}
    assert ssl_certs.ensure_ca_bundle(env, linux=False) is None and env == {}
