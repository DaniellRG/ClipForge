"""Keyframes and clip animations on text clips: they are drawn through ASS tags (\\move, \\t, \\fscx/\\fscy, \\frz, \\alpha)."""
import re

import pytest

from app.subs_ass import build_ass

W, H = 360, 640


def _text(**kw):
    c = {"id": "t", "track": "v1", "type": "text", "start": 1, "dur": 2, "x": .5, "y": .5, "scale": 1, "rot": 0, "opacity": 1,
         "text": {"content": "Hola", "size": .05, "color": "#ffffff"}}
    c.update(kw)
    return c


def _ass(clip, dur=10):
    proj = {"tracks": [{"id": "v1", "kind": "video"}], "clips": [clip]}
    return build_ass(proj, W, H, dur)


def _events(ass):
    return [line for line in ass.splitlines() if line.startswith("Dialogue:")]


def _move(event):
    """(x0, y0, x1, y1) of the event: a \\move segment, or a still \\pos."""
    m = re.search(r"\\move\((-?\d+),(-?\d+),(-?\d+),(-?\d+),0,(\d+)\)", event)
    if m:
        return tuple(int(g) for g in m.groups())[:4]
    p = re.search(r"\\pos\((-?\d+),(-?\d+)\)", event)
    return int(p.group(1)), int(p.group(2)), int(p.group(1)), int(p.group(2))


PLAIN = _ass(_text())


@pytest.mark.parametrize("extra", [{}, {"kf": {}}, {"kf": {"x": []}}, {"anim": {"in": {"type": "none"}}}, {"kf": "x"}, {"kf": {"x": [["a", 1]]}},
                                   {"anim": {"in": {"type": "evil}{\\fs999", "dur": 1}}}, {"anim": 7}])
def test_text_without_valid_motion_keeps_the_plain_event(extra):
    assert _ass(_text(**extra)) == PLAIN


def test_keyed_position_is_a_chain_of_move_tags_from_start_to_end():
    ass = _ass(_text(kf={"x": [[0, .2, "linear"], [1, .8, "linear"]]}))
    events = _events(ass)
    assert len(events) > 20
    first, last = _move(events[0]), _move(events[-1])
    assert first[0] == pytest.approx(W * .2, abs=2)
    assert last[2] == pytest.approx(W * .8, abs=2) and last[0] == last[2]            # held after the last key
    assert first[1] == int(H * .5) == first[3]                                       # y is not keyed
    ends = [_move(e) for e in events]
    for a, b in zip(ends, ends[1:]):
        assert (a[2], a[3]) == (b[0], b[1])                                          # every segment starts where the previous one ended


def test_events_are_contiguous_and_cover_exactly_the_clip_time():
    events = _events(_ass(_text(kf={"x": [[0, .2], [1, .8]]})))
    times = [re.match(r"Dialogue: 1,([\d:.]+),([\d:.]+),", e).groups() for e in events]
    assert times[0][0] == "0:00:01.00" and times[-1][1] == "0:00:03.00"
    for (_, end), (start, _) in zip(times, times[1:]):
        assert end == start


def test_event_count_stays_bounded_for_a_long_clip():
    assert len(_events(_ass(_text(dur=600, kf={"x": [[0, .2], [300, .8]]}), dur=700))) <= 800


def test_keyed_scale_rotation_and_opacity_use_t_transforms():
    ass = _ass(_text(kf={"scale": [[0, 1], [2, 2]], "rot": [[0, 0], [2, 90]], "opacity": [[0, 1], [2, 0]]}))
    events = _events(ass)
    assert all("\\t(0," in e for e in events)
    assert re.search(r"\\fscx100\\fscy100", events[0])                               # starts at the static scale
    last = events[-1]
    assert re.search(r"\\fscx(19\d|200)\\fscy(19\d|200)", last)                      # ends near twice the scale
    assert re.search(r"\\frz-?(8\d|90)", last) or re.search(r"\\frz-(8\d|90)", " ".join(events))
    assert "\\alpha&HFF&" in last or "\\alpha&HFE&" in last or "\\alpha&HFD&" in last   # nearly transparent at the end


def test_fade_in_animation_starts_transparent_and_ends_opaque():
    events = _events(_ass(_text(anim={"in": {"type": "fade", "dur": 1}})))
    assert "\\alpha&HFF&" in events[0]
    assert "\\alpha&H00&" in events[-1] or "\\alpha&H00&" in " ".join(events[-3:])


def test_slide_in_animation_starts_off_to_the_left():
    events = _events(_ass(_text(anim={"in": {"type": "left", "dur": 1}})))
    assert _move(events[0])[0] < 0
    assert _move(events[-1])[0] == int(W * .5)


def test_loop_animation_sways_the_text():
    events = _events(_ass(_text(anim={"loop": {"type": "sway", "speed": 1}})))
    angles = [float(m.group(1)) for e in events for m in [re.search(r"\\frz(-?[\d.]+)", e)] if m]
    assert max(angles) > 3 and min(angles) < -3


def test_motion_replaces_the_text_entrance_preset():
    ass = _ass(_text(text={"content": "Hola", "size": .05, "anim": "slide"}, kf={"x": [[0, .2], [1, .8]]}))
    assert "\\move" in ass
    plain = _events(_ass(_text(text={"content": "Hola", "size": .05, "anim": "slide"})))
    assert len(plain) < 10                                                            # the preset alone is only a few events
    assert len(_events(ass)) > 20
