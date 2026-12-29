"""Subject tracking ("Seguir a un sujeto") on small synthetic videos: no faces, scene cuts, motion fallback."""
import json

import pytest

cv2 = pytest.importorskip("cv2")
np = pytest.importorskip("numpy")

from app import tracking  # noqa: E402
from conftest import wait_job  # noqa: E402

W, H, FPS = 640, 360, 20


def _character(img, cx, cy):
    """A 'game character' with no face: a striped orange body and a dark head, seen from behind."""
    x, y = int(cx * W), int(cy * H)
    cv2.rectangle(img, (x - 22, y - 40), (x + 22, y + 40), (0, 140, 255), -1)
    for k in range(-40, 40, 10):
        cv2.line(img, (x - 22, y + k), (x + 22, y + k), (0, 60, 160), 2)
    cv2.circle(img, (x, y - 55), 16, (40, 40, 40), -1)


def _background(kind):
    img = np.zeros((H, W, 3), np.uint8)
    if kind == "a":
        img[:] = (60, 110, 60)
        cv2.rectangle(img, (0, 260), (W, H), (40, 70, 90), -1)
    elif kind == "b":
        img[:] = (150, 90, 30)
        cv2.circle(img, (520, 80), 50, (230, 230, 230), -1)
    else:
        img[:] = (30, 30, 120)
    return img


def _scene_a(t):           # 0–3 s: the character walks from x=0.2 to x=0.8
    return 0.2 + 0.2 * t


def _scene_b(t):           # 3–5 s: other angle, the character stands near the left and drifts right
    return 0.15 + 0.05 * (t - 3)


def _write(path, plan):
    out = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), FPS, (W, H))
    total = plan[-1][1]
    for i in range(int(total * FPS)):
        t = i / FPS
        for (a, b, fn) in plan:
            if a <= t < b:
                out.write(fn(t))
                break
    out.release()
    return path


def _a(t):
    img = _background("a"); _character(img, _scene_a(t), 0.5); return img


def _b(t):
    img = _background("b"); _character(img, _scene_b(t), 0.55); return img


def _empty_with_motion(t):      # 5–7 s: no character, a white ball moves on the right side
    img = _background("c")
    cv2.circle(img, (int(W * (0.7 + 0.05 * (t - 5))), 180), 25, (255, 255, 255), -1)
    return img


@pytest.fixture(scope="module")
def video(tmp_path_factory):
    return _write(tmp_path_factory.mktemp("trk") / "clip.avi", [(0, 3, _a), (3, 5, _b), (5, 7, _empty_with_motion)])


def _cam_at(keys, t):
    """Camera x at time t (keys are relative to the clip start, linearly interpolated)."""
    for (t0, x0), (t1, x1) in zip(keys, keys[1:]):
        if t0 <= t <= t1:
            return x0 if t1 == t0 else x0 + (x1 - x0) * (t - t0) / (t1 - t0)
    return keys[-1][1]


def _box_at(t, cx, cy=0.5):
    return [cx - 24 / W, cy - 75 / H, 48 / W, 120 / H]


def test_the_camera_follows_a_subject_without_a_face_before_and_after_the_marked_moment(video):
    r = tracking.follow(video, 0, 3, 1.5, _box_at(1.5, _scene_a(1.5)))
    keys = r["keys"]
    assert keys[0][0] == 0 and keys[-1][0] == pytest.approx(3, abs=0.01)
    for t in (0.3, 1.0, 2.0, 2.7):            # before and after the marked moment
        assert _cam_at(keys, t) == pytest.approx(_scene_a(t), abs=0.08), t
    assert r["found_pct"] >= 90


def test_at_a_scene_cut_the_camera_jumps_and_finds_the_subject_again(video):
    r = tracking.follow(video, 1, 4.9, 1.5, _box_at(1.5, _scene_a(1.5)))
    keys = r["keys"]                          # relative to start = 1 s
    assert r["cuts"] == 1
    before, after = _cam_at(keys, 3 - 1 - 0.2), _cam_at(keys, 3 - 1 + 0.3)
    assert before == pytest.approx(_scene_a(2.8), abs=0.08)
    assert after == pytest.approx(_scene_b(3.3), abs=0.08)
    jump = [(a, b) for a, b in zip(keys, keys[1:]) if b[0] - a[0] <= 0.05 and abs(b[1] - a[1]) > 0.3]
    assert len(jump) == 1 and jump[0][1][0] == pytest.approx(2.0, abs=0.15)   # no slow pan across the cut


def test_when_the_subject_is_gone_the_camera_goes_where_the_motion_is(video):
    r = tracking.follow(video, 1, 7, 1.5, _box_at(1.5, _scene_a(1.5)))
    assert r["cuts"] == 2
    assert _cam_at(r["keys"], 6 - 1) == pytest.approx(0.75, abs=0.1)
    assert r["found_pct"] < 80                # the empty scene counts as not found


def test_the_mil_fallback_still_follows_when_the_bundled_model_is_missing(video, monkeypatch):
    monkeypatch.setattr(tracking, "VIT_MODEL", tracking.MODELS / "missing.onnx")
    r = tracking.follow(video, 0, 3, 1.0, _box_at(1.0, _scene_a(1.0)))
    assert _cam_at(r["keys"], 2.0) == pytest.approx(_scene_a(2.0), abs=0.1)


def test_camera_keys_snap_at_cuts_and_glide_inside_a_shot():
    seq = [0.2] * 8 + [0.25] * 8 + [0.8] * 8
    keys = tracking.camera_keys(seq, {16}, 8, 3.0)
    assert keys[0] == (0.0, 0.2) and keys[-1][0] == 3.0
    assert _cam_at(keys, 1.99) == pytest.approx(0.2, abs=0.06)     # a 0.05 step stays inside the dead zone
    assert _cam_at(keys, 2.0) == pytest.approx(0.8, abs=1e-6)       # the cut snaps


# ---- endpoint ----
def _asset(path, duration_ms=7000):
    from app import db
    return db.ex("INSERT INTO assets(name,kind,source_type,path,duration_ms,width,height,has_audio) VALUES(?,?,?,?,?,?,?,0)",
                 ("clip", "video", "path", str(path), duration_ms, W, H))


def test_track_endpoint_returns_absolute_camera_keys(client, video):
    aid = _asset(video)
    r = client.post(f"/api/assets/{aid}/track", json={"start": 0.5, "end": 2.5, "t": 1.5, "box": _box_at(1.5, _scene_a(1.5))})
    assert r.status_code == 200
    job = wait_job(r.get_json()["job_id"], 60)
    assert job["status"] == "done", job
    res = json.loads(job["result"])
    assert res["keys"][0][0] == pytest.approx(0.5) and res["keys"][-1][0] == pytest.approx(2.5, abs=0.01)
    assert _cam_at([[t - 0.5, x] for t, x in res["keys"]], 1.0) == pytest.approx(_scene_a(1.5), abs=0.08)
    assert res["found_pct"] >= 90 and res["cuts"] == 0


@pytest.mark.parametrize("body, msg", [
    ({"start": 0, "end": 2, "t": 3, "box": [0.4, 0.3, 0.1, 0.3]}, "momento"),
    ({"start": 0, "end": 2, "t": 1, "box": [0.95, 0.3, 0.2, 0.3]}, "recuadro"),
    ({"start": 0, "end": 2, "t": 1, "box": [0.4, 0.3, 0]}, "recuadro"),
    ({"start": 2, "end": 1, "t": 1, "box": [0.4, 0.3, 0.1, 0.3]}, "tramo"),
])
def test_track_endpoint_rejects_bad_requests(client, video, body, msg):
    aid = _asset(video)
    r = client.post(f"/api/assets/{aid}/track", json=body)
    assert r.status_code == 400 and msg in r.get_json()["error"]


# ---- several subjects (a cut-scene dialogue: shot / reverse shot) ----
def _other(img, cx, cy, mouth_open=False):
    """Character B: a teal body with white dots and a light head; its 'mouth' flickers when it talks."""
    x, y = int(cx * W), int(cy * H)
    cv2.rectangle(img, (x - 26, y - 38), (x + 26, y + 42), (160, 160, 0), -1)
    for dx in (-14, 0, 14):
        for dy in (-20, 0, 20):
            cv2.circle(img, (x + dx, y + dy), 4, (255, 255, 255), -1)
    cv2.circle(img, (x, y - 56), 18, (200, 200, 230), -1)
    if mouth_open:
        cv2.rectangle(img, (x - 12, y + 18), (x + 12, y + 34), (20, 20, 20), -1)


def _talking(img, cx, cy, mouth_open):
    _character(img, cx, cy)
    x, y = int(cx * W), int(cy * H)
    if mouth_open:
        cv2.rectangle(img, (x - 10, y + 18), (x + 10, y + 34), (255, 255, 255), -1)


def _dialogue(t):
    flick = int(t * 10) % 2 == 0
    if t < 2:                      # shot 1: A alone, talking
        img = _background("a"); _talking(img, 0.3, 0.5, flick)
    elif t < 4:                    # shot 2: B alone, talking
        img = _background("b"); _other(img, 0.7, 0.55, flick)
    elif t < 6:                    # shot 3: both, B talks, A is still
        img = _background("c"); _character(img, 0.25, 0.5); _other(img, 0.75, 0.55, flick)
    else:                          # shot 4: back to A alone
        img = _background("a"); _talking(img, 0.6, 0.5, flick)
    return img


@pytest.fixture(scope="module")
def dialogue(tmp_path_factory):
    return _write(tmp_path_factory.mktemp("dlg") / "dialogue.avi", [(0, 8, _dialogue)])


def _box_b(cx, cy=0.55):
    return [cx - 28 / W, cy - 76 / H, 56 / W, 120 / H]


def test_with_two_marked_subjects_each_shot_follows_the_one_on_screen(dialogue):
    subjects = [{"t": 1.0, "box": _box_at(1.0, 0.3)}, {"t": 3.0, "box": _box_b(0.7)}]
    r = tracking.follow_many(dialogue, 0, 7.9, subjects)
    keys = r["keys"]
    assert r["cuts"] == 3
    assert _cam_at(keys, 1.0) == pytest.approx(0.3, abs=0.08)      # A
    assert _cam_at(keys, 3.0) == pytest.approx(0.7, abs=0.08)      # B
    assert _cam_at(keys, 7.0) == pytest.approx(0.6, abs=0.08)      # A again, after it was gone for 4 s
    assert [s["found_pct"] for s in r["subjects"]] and all(s["found_pct"] > 0 for s in r["subjects"])


def test_when_both_are_on_screen_the_camera_stays_on_the_one_talking(dialogue):
    subjects = [{"t": 1.0, "box": _box_at(1.0, 0.3)}, {"t": 3.0, "box": _box_b(0.7)}]
    keys = tracking.follow_many(dialogue, 0, 7.9, subjects)["keys"]
    for t in (4.6, 5.0, 5.6):
        assert _cam_at(keys, t) == pytest.approx(0.75, abs=0.08), t


def test_a_single_subject_is_not_found_again_on_another_marked_subject(dialogue):
    subjects = [{"t": 1.0, "box": _box_at(1.0, 0.3)}, {"t": 3.0, "box": _box_b(0.7)}]
    r = tracking.follow_many(dialogue, 0, 7.9, subjects)
    a, b = r["subjects"]
    # A is on screen in shots 1, 3 and 4 (6 of 8 s); B in shots 2 and 3 (4 of 8 s).
    assert 60 <= a["found_pct"] <= 85 and 40 <= b["found_pct"] <= 60, r["subjects"]


def test_track_endpoint_accepts_several_subjects(client, dialogue):
    aid = _asset(dialogue, 8000)
    body = {"start": 0, "end": 7.9, "subjects": [{"t": 1.0, "box": _box_at(1.0, 0.3)}, {"t": 3.0, "box": _box_b(0.7)}]}
    r = client.post(f"/api/assets/{aid}/track", json=body)
    assert r.status_code == 200
    job = wait_job(r.get_json()["job_id"], 120)
    assert job["status"] == "done", job
    res = json.loads(job["result"])
    assert len(res["subjects"]) == 2 and res["cuts"] == 3


@pytest.mark.parametrize("subjects, msg", [
    ([], "sujeto"),
    ([{"t": 1, "box": [0.4, 0.3, 0.1, 0.3]}] * 7, "6"),
    ([{"t": 9, "box": [0.4, 0.3, 0.1, 0.3]}], "momento"),
    ([{"t": 1, "box": [0.4, 0.3]}], "recuadro"),
])
def test_track_endpoint_rejects_bad_subject_lists(client, dialogue, subjects, msg):
    aid = _asset(dialogue, 8000)
    r = client.post(f"/api/assets/{aid}/track", json={"start": 0, "end": 7.9, "subjects": subjects})
    assert r.status_code == 400 and msg in r.get_json()["error"]


def _shot3(a_talks, b_talks):
    def frame(t):
        if 4 <= t < 6:
            flick = int(t * 10) % 2 == 0
            img = _background("c")
            _talking(img, 0.25, 0.5, a_talks and flick)
            _other(img, 0.75, 0.55, b_talks and flick)
            return img
        return _dialogue(t)
    return frame


def test_the_camera_goes_to_whoever_talks_not_to_the_bigger_one(tmp_path):
    video = _write(tmp_path / "a_talks.avi", [(0, 8, _shot3(True, False))])
    subjects = [{"t": 1.0, "box": _box_at(1.0, 0.3)}, {"t": 3.0, "box": _box_b(0.7)}]
    keys = tracking.follow_many(video, 0, 7.9, subjects)["keys"]
    for t in (4.6, 5.0, 5.6):
        assert _cam_at(keys, t) == pytest.approx(0.25, abs=0.08), t


def test_when_both_talk_the_camera_does_not_bounce_between_them(tmp_path):
    video = _write(tmp_path / "both_talk.avi", [(0, 8, _shot3(True, True))])
    subjects = [{"t": 1.0, "box": _box_at(1.0, 0.3)}, {"t": 3.0, "box": _box_b(0.7)}]
    keys = tracking.follow_many(video, 0, 7.9, subjects)["keys"]
    inside = [_cam_at(keys, 4.1 + k * 0.1) for k in range(19)]
    assert inside and max(inside) - min(inside) < 0.1, inside


# ---- a subject partly outside the frame (reported: "'NoneType' object has no attribute 'mean'") ----
@pytest.mark.parametrize("box", [(-0.05, 0.3, 0.2, 0.4), (0.3, 0.9, 0.2, 0.4), (-0.2, -0.2, 0.1, 0.1), (1.1, 0.3, 0.2, 0.2)])
def test_talk_of_a_box_past_the_frame_edge_is_a_number(box):
    import numpy as np
    a = np.zeros((270, 480), np.uint8)
    b = a.copy()
    b[:, :] = 40
    v = tracking._talk(cv2, a, b, box)
    assert isinstance(v, float) and v >= 0


def _edge_dialogue(t):
    flick = int(t * 10) % 2 == 0
    if t < 2:
        img = _background("a"); _talking(img, 0.3, 0.5, flick)
    else:                      # both on screen; A walks out through the left edge while B talks
        img = _background("c")
        _character(img, max(-0.02, 0.25 - (t - 2) * 0.12), 0.5)
        _other(img, 0.75, 0.55, flick)
    return img


def test_two_subjects_keep_working_when_one_leaves_through_the_edge(tmp_path):
    video = _write(tmp_path / "edge.avi", [(0, 5, _edge_dialogue)])
    subjects = [{"t": 1.0, "box": _box_at(1.0, 0.3)}, {"t": 3.0, "box": _box_b(0.75)}]
    r = tracking.follow_many(video, 0, 4.9, subjects)
    assert r["keys"] and len(r["subjects"]) == 2
    assert _cam_at(r["keys"], 4.5) == pytest.approx(0.75, abs=0.1)
