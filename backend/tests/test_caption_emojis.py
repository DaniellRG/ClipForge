"""Emojis over captions (clip-tools S2): same choice as the preview, colour PNGs in the export."""
import json
from pathlib import Path

import pytest

from app import emojis, timeline_render

VEC = json.loads((Path(__file__).parent / "snapshots" / "emoji_vectors.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("text, code", VEC["pick"])
def test_pick_matches_the_shared_vectors(text, code):
    assert emojis.pick(text) == code


def test_every_listed_emoji_has_its_png():
    codes = [c for c, _ in emojis.load()]
    assert len(codes) >= 40 and all(emojis.png(c).is_file() for c in codes)


def _cap(start, text, cid=None):
    words = [[w, i * 0.2, i * 0.2 + 0.2] for i, w in enumerate(text.split())]
    return {"id": cid or f"c{start}", "type": "caption", "track": "s", "start": start, "dur": 0.9, "x": .5, "y": .8,
            "caption": {"words": words}}


def _proj(caps, emoji=True):
    return {"tracks": [{"id": "s", "kind": "text", "name": "Subtítulos"}], "clips": caps,
            "captionStyle": {"size": .05, "emoji": emoji}}


@pytest.mark.parametrize("text, fs, W, upper, n", VEC["lines"])
def test_line_estimate_vectors(text, fs, W, upper, n):
    assert emojis.lines(text, fs, W, upper) == n


def test_plan_keeps_one_emoji_per_phrase_and_a_gap_between_them():
    caps = [_cap(t, txt) for t, txt in VEC["plan"]["captions"]]
    got = [[u["start"], u["code"]] for u in emojis.plan(_proj(caps), 1080, 1920, 10)]
    assert got == VEC["plan"]["expect"]


def test_plan_is_empty_when_the_switch_is_off_and_a_clip_can_turn_it_off():
    caps = [_cap(0, "Esto es increíble")]
    assert emojis.plan(_proj(caps, emoji=False), 1080, 1920, 10) == []
    caps[0]["style"] = {"emoji": False}
    assert emojis.plan(_proj(caps), 1080, 1920, 10) == []


def test_the_emoji_sits_above_the_phrase_and_scales_with_the_text():
    (u,) = emojis.plan(_proj([_cap(0, "increíble")]), 1080, 1920, 10)
    fs = 1920 * .05
    assert u["size"] == round(fs * emojis.SIZE_EM)
    assert u["x"] == round(540 - u["size"] / 2) and u["y"] + u["size"] <= 1920 * .8 - fs * .5


def test_a_caption_that_wraps_to_two_lines_keeps_the_emoji_above_its_first_line():
    one = emojis.plan(_proj([_cap(0, "increíble")]), 1080, 1920, 10)[0]
    long_text = "esto es increíble de verdad"
    two = emojis.plan(_proj([_cap(0, long_text)]), 1080, 1920, 10)[0]
    fs = 1920 * .05
    assert emojis.lines(long_text, fs, 1080) == 2 and emojis.lines("increíble", fs, 1080) == 1
    text_top = 1920 * .8 - 2 * emojis.LINE_EM * fs / 2
    assert two["y"] + two["size"] <= text_top
    assert abs((one["y"] - two["y"]) - emojis.LINE_EM * fs / 2) <= 1


def test_export_overlays_the_colour_png_only_when_enabled():
    inputs, maps, fc, warns, D, has_ass = timeline_render.build_command(_proj([_cap(0, "increíble")]), {}, 1080, 1920, 30)
    assert str(emojis.png("1f525")) in inputs and "overlay=" in fc and "between(t,0.000,0.900)" in fc
    inputs, maps, fc, *_ = timeline_render.build_command(_proj([_cap(0, "increíble")], emoji=False), {}, 1080, 1920, 30)
    assert str(emojis.png("1f525")) not in inputs
