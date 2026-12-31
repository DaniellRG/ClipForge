from pathlib import Path


def test_studio_excludes_optional_features(client):
    from app.main import app
    assert not any("vincular" in rule.rule for rule in app.url_map.iter_rules())
    assert client.post("/api/vincular/state", json={}).status_code in (404, 405)
    assert client.get("/js/vincular.js").status_code == 404
    root = Path(__file__).parents[1] / "app"
    for path in (root / "static").rglob("*"):
        if path.suffix in {".html", ".css", ".js"}:
            assert "vincular" not in path.read_text(encoding="utf8").lower(), path
    assert not (root / "social_transport.py").exists()
    assert not (root / "vincular.py").exists()


def test_upgrade_leaves_legacy_data_dormant(tmp_path):
    import os
    import subprocess
    import sys

    legacy = tmp_path / "vincular"
    legacy.mkdir()
    original = legacy / "oauth_secrets.json"
    original.write_bytes(b"{}")
    subprocess.run(
        [sys.executable, "-c", """
import sys
from app import main
main.startup_housekeeping()
assert "app.vincular" not in sys.modules
assert "app.social_transport" not in sys.modules
"""],
        cwd=Path(__file__).parents[1],
        env=dict(os.environ, CLIPFORGE_STORAGE=str(tmp_path), CLIPFORGE_SOCIAL_LIVE="1"),
        check=True,
        timeout=30,
    )
    assert list(legacy.iterdir()) == [original]
    assert original.read_bytes() == b"{}"
