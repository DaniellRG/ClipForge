"""Saved "Mi estilo" presets (creator-tools S2)."""
import pytest

from app import db

STYLE = {
    "aspect": "9:16",
    "captionStyle": {"font": "Arial Black", "base": "#FFFFFF", "hl": "#FFE14A", "size": 0.05, "upper": True},
    "text": {"font": "Impact", "color": "#ffe14a", "stroke": "#000000", "strokeW": 0.1, "bg": "#000000", "bgOpacity": 0,
             "bold": True, "italic": False, "upper": True, "anim": "pop", "shadow": 0, "size": 0.08},
    "silence": {"noise_db": -40, "min_dur": 0.8, "pad": 0.1},
}


@pytest.fixture(autouse=True)
def clean_styles():
    db.ex("DELETE FROM styles")
    yield


def test_save_list_update_and_delete(client):
    r = client.post("/api/styles", json={"name": "  Reels rápidos ", "data": STYLE})
    assert r.status_code == 201
    sid = r.get_json()["id"]
    rows = client.get("/api/styles").get_json()
    assert [(x["id"], x["name"]) for x in rows] == [(sid, "Reels rápidos")]
    assert rows[0]["data"]["silence"] == {"noise_db": -40.0, "min_dur": 0.8, "pad": 0.1}
    assert rows[0]["data"]["captionStyle"]["font"] == "Arial Black"
    again = client.post("/api/styles", json={"name": "Reels rápidos", "data": {**STYLE, "aspect": "16:9"}})
    assert again.status_code == 201 and again.get_json()["id"] == sid
    assert client.get("/api/styles").get_json()[0]["data"]["aspect"] == "16:9"
    assert client.delete(f"/api/styles/{sid}").status_code == 200
    assert client.get("/api/styles").get_json() == []
    assert client.delete(f"/api/styles/{sid}").status_code == 404


def test_partial_style_is_accepted(client):
    r = client.post("/api/styles", json={"name": "Solo formato", "data": {"aspect": "1:1"}})
    assert r.status_code == 201
    assert client.get("/api/styles").get_json()[0]["data"] == {"aspect": "1:1"}


@pytest.mark.parametrize("body, message", [
    ({"name": "", "data": STYLE}, "El nombre debe tener entre 1 y 60 caracteres."),
    ({"name": "x" * 61, "data": STYLE}, "El nombre debe tener entre 1 y 60 caracteres."),
    ({"name": "A", "data": []}, "El estilo no es válido."),
    ({"name": "A", "data": {"aspect": "9:16", "script": "x"}}, "El estilo contiene opciones no compatibles."),
    ({"name": "A", "data": {"aspect": "2:1"}}, "El formato no es válido."),
    ({"name": "A", "data": {"captionStyle": {"base": "red"}}}, "El color base no es válido."),
    ({"name": "A", "data": {"text": {"color": "javascript:x"}}}, "El color del texto no es válido."),
    ({"name": "A", "data": {"text": {"anim": "explode"}}}, "La animación del texto no es válida."),
    ({"name": "A", "data": {"text": {"onload": 1}}}, "El texto contiene opciones no compatibles."),
    ({"name": "A", "data": {"silence": {"noise_db": 5}}}, "El nivel de ruido debe estar entre -90 y 0 dB."),
    ({"name": "A", "data": {"silence": {"min_dur": 0}}}, "La duración mínima debe estar entre 0,1 y 10 segundos."),
    ({"name": "A", "data": {"silence": {"pad": 1}}}, "El margen debe estar entre 0 y 0,5 segundos."),
    ({"name": "A", "data": {"captionStyle": {"font": "x" * 70000}}}, "El estilo es demasiado grande."),
])
def test_invalid_styles_are_rejected_and_nothing_is_saved(client, body, message):
    r = client.post("/api/styles", json=body)
    assert r.status_code == 400
    assert r.get_json()["error"] == message
    assert client.get("/api/styles").get_json() == []


def test_caption_style_endpoint_keeps_its_validation(client):
    r = client.post("/api/caption-styles", json={"name": "K", "style": {"base": "red"}})
    assert r.status_code == 400 and r.get_json()["error"] == "El color base no es válido."
    assert client.post("/api/caption-styles", json={"name": "K", "style": {"base": "#FFFFFF", "size": 9}}).status_code == 200


def test_non_text_format_is_rejected_not_a_server_error(client):
    r = client.post("/api/styles", json={"name": "a", "data": {"aspect": ["9:16"]}})
    assert r.status_code == 400 and r.get_json()["error"] == "El formato no es válido."
