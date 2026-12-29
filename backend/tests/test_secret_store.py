"""AI provider keys live in the system's secure store, never as plain text in the storage folder."""
import subprocess
import sys

import pytest

from app import config, secret_store

KEY = "sk-test-1234567890abcdefXYZ"


def _plain_text_anywhere(needle):
    for f in config.STORAGE.rglob("*"):
        if f.is_file():
            try:
                if needle.encode() in f.read_bytes():
                    return f
            except OSError:
                pass
    return None


@pytest.mark.skipif(sys.platform != "win32", reason="DPAPI is Windows only")
def test_windows_keeps_the_key_encrypted_for_this_user():
    secret_store.set_key("openai", KEY)
    assert secret_store.get_key("openai") == KEY and secret_store.has_key("openai")
    assert _plain_text_anywhere(KEY) is None
    secret_store.delete_key("openai")
    assert secret_store.get_key("openai") is None and not secret_store.has_key("openai")


@pytest.mark.skipif(sys.platform != "win32", reason="DPAPI is Windows only")
def test_a_tampered_blob_reads_as_no_key():
    secret_store.set_key("gemini", KEY)
    path = secret_store._dpapi_path()
    path.write_text(path.read_text().replace('"gemini": "', '"gemini": "AAAA'), encoding="utf-8")
    assert secret_store.get_key("gemini") is None


def test_linux_uses_secret_tool_and_passes_the_key_on_stdin(monkeypatch):
    calls, vault = [], {}
    def run(cmd, input=None, capture_output=True, text=True, timeout=None):
        calls.append((cmd, input))
        account = cmd[cmd.index("account") + 1]
        if cmd[1] == "store":
            vault[account] = input
            return subprocess.CompletedProcess(cmd, 0, "", "")
        if cmd[1] == "lookup":
            return subprocess.CompletedProcess(cmd, 0 if account in vault else 1, vault.get(account, ""), "")
        vault.pop(account, None)
        return subprocess.CompletedProcess(cmd, 0, "", "")
    monkeypatch.setattr(secret_store.sys, "platform", "linux")
    monkeypatch.setattr(secret_store.shutil, "which", lambda n: "/usr/bin/secret-tool")
    monkeypatch.setattr(secret_store.subprocess, "run", run)
    secret_store.set_key("claude", KEY)
    assert secret_store.get_key("claude") == KEY
    assert all(KEY not in " ".join(c) for c, _ in calls)          # never on the command line (visible in ps)
    assert calls[0][1] == KEY
    secret_store.delete_key("claude")
    assert secret_store.get_key("claude") is None
    assert _plain_text_anywhere(KEY) is None


def test_linux_without_a_secure_store_refuses_instead_of_writing_plain_text(monkeypatch):
    monkeypatch.setattr(secret_store.sys, "platform", "linux")
    monkeypatch.setattr(secret_store.shutil, "which", lambda n: None)
    ok, why = secret_store.available()
    assert not ok and "secret-tool" in why
    with pytest.raises(secret_store.StoreUnavailable, match="secret-tool"):
        secret_store.set_key("claude", KEY)
    assert secret_store.get_key("claude") is None
    assert _plain_text_anywhere(KEY) is None


@pytest.mark.parametrize("bad", ["", "short", "has space inside the key", "x" * 401, "line\nbreak-1234567"])
def test_rejects_keys_that_cannot_be_real(bad):
    with pytest.raises(ValueError):
        secret_store.set_key("openai", bad)


def test_rejects_unknown_providers():
    with pytest.raises(ValueError):
        secret_store.set_key("../../etc", KEY)
