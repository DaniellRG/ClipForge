"""Animated text export (creator-tools S5): ASS override tags per animation."""
import pytest

from app import db
from app.subs_ass import _text_event

STYLE_BASE = {"font": "Arial", "color": "#ffffff", "size": 0.05, "anim": "none"}


def ev(anim, content="Hola", s0=0.0, e0=4.0, **extra):
    c = {"type": "text", "x": .5, "y": .5, "text": {**STYLE_BASE, "content": content, "anim": anim, **extra}}
    return _text_event(c, 1080, 1920, 540, 960, s0, e0)


def test_pop_and_fade_output_is_unchanged():
    assert "\\fscx70\\fscy70\\t(0,160,\\fscx100\\fscy100)" in ev("pop")
    assert "\\fad(250,250)" in ev("fade")
    assert "\\t(" not in ev("none") and "\\fad" not in ev("none")


def test_bounce_overshoots_with_two_scale_stages():
    e = ev("bounce")
    assert "\\fscx50\\fscy50" in e
    assert "\\t(0,240,0.4,\\fscx112\\fscy112)" in e
    assert "\\t(240,400,0.4,\\fscx100\\fscy100)" in e


def test_zoom_scales_down_with_ease_out_accel():
    e = ev("zoom")
    assert "\\fscx200\\fscy200" in e and "\\t(0,400,0.4,\\fscx100\\fscy100" in e


def test_blur_unblurs_and_fades_in_with_ease_out():
    e = ev("blur")
    assert "\\blur" in e and "\\t(0,400,0.4,\\blur0" in e and "\\alpha&HFF&" in e


def test_slide_is_split_into_eased_move_segments():
    lines = ev("slide").split("\n")
    assert len(lines) == 5
    assert all("\\move(" in ln for ln in lines[:4])
    assert "\\pos(540,960)" in lines[4]
    # first segment moves the most (ease-out)
    def dy(ln):
        a = ln.split("\\move(")[1].split(")")[0].split(",")
        return abs(int(a[3]) - int(a[1]))
    assert dy(lines[0]) > dy(lines[1]) > dy(lines[3])
    assert lines[4].split(",")[1] == "0:00:00.40"


def test_typewriter_reveals_each_character_in_order():
    e = ev("typewriter", content="Hi!", e0=20.0)
    assert e.count("\\alpha&HFF&") == 3
    assert "\\t(0,1,\\alpha&H00&)" in e
    assert "\\t(50,51,\\alpha&H00&)" in e
    assert "\\t(100,101,\\alpha&H00&)" in e
    assert "}!" in e


def test_typewriter_is_capped_by_half_the_clip_and_keeps_line_breaks():
    e = ev("typewriter", content="abcd\nefgh", s0=0, e0=0.8)  # cap 0.4 s over 8 chars -> 50 ms... min(.05, .4/8)
    assert "\\N" in e
    assert "\\t(350,351,\\alpha&H00&)" in e
    e2 = ev("typewriter", content="a" * 100, s0=0, e0=4.0)  # cap 1.5 s -> 15 ms
    assert "\\t(1485,1486," in e2


@pytest.mark.parametrize("anim", ["bounce", "slide", "zoom", "blur", "typewriter"])
def test_new_animations_are_accepted_by_style_validation(client, anim):
    db.ex("DELETE FROM styles")
    r = client.post("/api/styles", json={"name": "A " + anim, "data": {"text": {"anim": anim}}})
    assert r.status_code == 201, r.get_data(as_text=True)
