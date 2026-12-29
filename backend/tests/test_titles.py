"""Catchy title generator (S2) and the /hooks route that serves it (S3)."""
import re

import pytest

from app import db, titles

NAME = "Mistery Box de Cartas Pokémon $1 vs $10.000 — Clip 1"
TRANSCRIPT = "Empecé a 10, si hombre. 500. No puede ser, me salió la carta más cara."
CASES = [
    (NAME, TRANSCRIPT),
    ("Probé el iPhone 17 por 30 días", ""),
    ("reaccionando a mi primer video", ""),
    ("iPhone vs Android", ""),
    ("VID_20250101_123456.mp4", "Hoy vamos a hablar de la pizza. La pizza napolitana es mi favorita."),
]


# ---------- topic and signal extraction ----------

def test_topic_from_a_name_with_money_vs_and_clip_suffix():
    a = titles.analyze(NAME)
    assert a["topic"] == "Mystery Box de cartas Pokémon"
    assert a["money"] == ["$1", "$10.000"]
    assert a["vs"] == ["$1", "$10.000"]


def test_topic_duration_and_verb_from_a_first_person_name():
    a = titles.analyze("Probé el iPhone 17 por 30 días")
    assert a["topic"] == "iPhone 17"
    assert a["duration"] == "30 días"
    assert a["verb"] == "Probé"


def test_topic_after_a_gerund_keeps_the_possessive():
    assert titles.analyze("reaccionando a mi primer video")["topic"] == "mi primer video"


def test_vs_without_money_compares_names():
    a = titles.analyze("iPhone vs Android")
    assert a["vs"] == ["iPhone", "Android"] and a["money"] == []


def test_file_noise_is_removed_from_the_name():
    assert titles.analyze("Pizza gigante en casa.mp4 | Mi Canal")["topic"] == "Pizza gigante en casa"


def test_a_junk_name_falls_back_to_the_transcript():
    a = titles.analyze("VID_20250101_123456.mp4", "La pizza napolitana. La pizza es genial. Pizza para todos.")
    assert "pizza" in a["topic"].lower()


def test_no_name_and_no_transcript_still_gives_a_topic():
    assert titles.analyze("", "")["topic"]


# ---------- generated titles ----------

@pytest.mark.parametrize("name,text", CASES)
def test_every_title_mentions_the_topic(name, text):
    r = titles.generate(name, text)
    assert r["ideas"]
    for i in r["ideas"]:
        low = i["text"].lower()
        assert r["topic"].lower() in low or r["topic_short"].lower() in low, i["text"]


@pytest.mark.parametrize("name,text", CASES)
def test_no_title_copies_a_transcript_sentence(name, text):
    sents = {re.sub(r"\W+", " ", s).strip().lower() for s in re.split(r"(?<=[.?!])\s+", text) if s.strip()}
    for i in titles.generate(name, text)["ideas"]:
        assert re.sub(r"\W+", " ", i["text"]).strip().lower() not in sents


@pytest.mark.parametrize("name,text", CASES)
def test_lengths_are_within_30_and_70(name, text):
    for seed in range(3):
        for i in titles.generate(name, text, seed)["ideas"]:
            assert 30 <= len(i["text"]) <= 70, i["text"]


@pytest.mark.parametrize("name,text", CASES)
def test_grammar_is_clean(name, text):
    for seed in range(4):
        for i in titles.generate(name, text, seed)["ideas"]:
            t = i["text"]
            assert "  " not in t and ".." not in t and "¿¿" not in t and "??" not in t and "!!" not in t, t
            assert t.count("¿") == t.count("?") and t.count("¡") == t.count("!"), t
            assert "{" not in t and "}" not in t and not re.search(r"\$(?!\s?\d)", t), t
            assert not re.search(r"\b(\w+) \1\b", t, re.I), t
            assert not re.search(r"\b(de|a) el\b", t, re.I), t
            assert not re.search(r"\s[,.:;?!]", t) and not t.endswith((":", ",")), t
            assert t[0] in "¿¡«" or t[0].isupper() or t[0].isdigit() or t[0] == "$" \
                   or re.match(r"[a-z]+[A-Z]", t), t


@pytest.mark.parametrize("name,text", CASES)
def test_twelve_ideas_with_at_least_four_types_and_scores(name, text):
    ideas = titles.generate(name, text)["ideas"]
    assert len(ideas) == 12
    assert len({i["type"] for i in ideas}) >= 4
    assert len({i["text"].lower() for i in ideas}) == 12
    assert all(set(i) == {"text", "type", "score"} and 0 <= i["score"] <= 100 for i in ideas)


def test_the_formula_library_is_large_and_covers_every_type():
    assert len(titles.FORMULAS) >= 40
    assert {t for t, _ in titles.FORMULAS} == {"Curiosidad", "Reto/Experimento", "Dinero", "Comparación",
                                               "Advertencia", "Pregunta", "Lista/Top", "Reacción"}


def test_formulas_with_missing_slots_are_skipped():
    out = [i["text"] for i in titles.generate("Probé el iPhone 17 por 30 días")["ideas"]]
    assert not any("$" in t for t in out)  # no money in the input, so no money titles with empty slots


def test_money_and_vs_titles_use_the_real_amounts():
    out = " ".join(i["text"] for s in range(3) for i in titles.generate(NAME, TRANSCRIPT, s)["ideas"])
    assert "$10.000" in out and "$1 vs $10.000" in out


def test_deterministic_for_the_same_input_and_seed():
    assert titles.generate(NAME, TRANSCRIPT, 2) == titles.generate(NAME, TRANSCRIPT, 2)


@pytest.mark.parametrize("name,text", CASES[:3])
def test_another_seed_gives_mostly_new_titles(name, text):
    a = {i["text"] for i in titles.generate(name, text, 0)["ideas"]}
    b = {i["text"] for i in titles.generate(name, text, 1)["ideas"]}
    assert len(a & b) <= 2


def test_articles_agree_with_the_noun():
    out = " ".join(i["text"] for s in range(4) for i in titles.generate(NAME, TRANSCRIPT, s)["ideas"])
    assert "la Mystery Box" in out.replace("La Mystery Box", "la Mystery Box")
    assert not re.search(r"\b(el|del) Mystery Box", out, re.I)
    out = " ".join(i["text"] for s in range(4) for i in titles.generate("Probé el iPhone 17 por 30 días", "", s)["ideas"])
    assert not re.search(r"\b(la|de la) iPhone", out, re.I)


# ---------- route ----------

def _asset(name="Probé el iPhone 17 por 30 días", segs=()):
    aid = db.ex("INSERT INTO assets(name,kind,source_type,path,duration_ms,has_audio) VALUES(?,?,?,?,?,?)",
                (name, "video", "path", "x.mp4", 60000, 1))
    for a, b, t in segs:
        db.ex("INSERT INTO segments(asset_id,start_ms,end_ms,text) VALUES(?,?,?,?)", (aid, a, b, t))
    return aid


def test_route_returns_topic_ideas_and_options(client):
    aid = _asset(segs=[(0, 4000, "No puede ser, es increíble.")])
    r = client.get(f"/api/assets/{aid}/hooks").get_json()
    assert r["topic"] == "iPhone 17"
    assert len(r["ideas"]) == 12 and all({"text", "type", "score"} <= set(i) for i in r["ideas"])
    assert r["options"] == [i["text"] for i in r["ideas"]]
    assert "increíble" in r["text"]


def test_route_works_without_transcript_and_without_range(client):
    aid = _asset()
    r = client.get(f"/api/assets/{aid}/hooks")
    assert r.status_code == 200
    j = r.get_json()
    assert j["text"] == "" and j["ideas"] and j["topic"] == "iPhone 17"


def test_route_without_range_uses_the_whole_transcript_and_a_range_narrows_it(client):
    aid = _asset(segs=[(0, 4000, "Primero."), (500000, 504000, "Muy tarde.")])
    assert "Muy tarde" in client.get(f"/api/assets/{aid}/hooks").get_json()["text"]
    narrow = client.get(f"/api/assets/{aid}/hooks?start=0&end=10").get_json()["text"]
    assert "Primero" in narrow and "Muy tarde" not in narrow


def test_route_seed_and_page_give_other_ideas(client):
    aid = _asset(NAME)
    a = [i["text"] for i in client.get(f"/api/assets/{aid}/hooks").get_json()["ideas"]]
    b = [i["text"] for i in client.get(f"/api/assets/{aid}/hooks?seed=1").get_json()["ideas"]]
    c = [i["text"] for i in client.get(f"/api/assets/{aid}/hooks?page=1").get_json()["ideas"]]
    assert len(set(a) & set(b)) <= 2 and b == c


def test_route_unknown_asset_is_404(client):
    assert client.get("/api/assets/9999/hooks").status_code == 404


@pytest.mark.parametrize("q", ["start=10&end=5", "start=-1&end=5", "start=abc", "seed=x", "seed=-1"])
def test_route_bad_range_or_seed_is_400(client, q):
    aid = _asset()
    assert client.get(f"/api/assets/{aid}/hooks?{q}").status_code == 400


# ---------- ideas from what the clip says (smart-titles S1, S2) ----------

GAMEPLAY = ("Bueno chicos, hoy entramos a la cueva del dragón. La cueva del dragón es enorme. "
            "Cuidado que viene Malenia por la izquierda. ¡No puede ser, me mató de un golpe! "
            "¿Cómo se le gana a Malenia? Volvemos a la cueva del dragón con más vida.")


def test_the_topic_is_a_key_phrase_of_what_is_said_not_one_word():
    a = titles.analyze("VID_20251228_101010.mp4", GAMEPLAY)
    assert a["topic"].lower() == "cueva del dragón"


def test_content_finds_names_a_strong_line_and_a_question():
    c = titles.content(GAMEPLAY)
    assert "Malenia" in c["names"]
    assert c["quote"] == "No puede ser, me mató de un golpe"
    assert c["question"] == "¿Cómo se le gana a Malenia?"


def test_ideas_quote_the_strong_line_and_use_the_question_and_the_names():
    texts = [i["text"] for seed in range(3) for i in titles.generate("VID_20251228_101010.mp4", GAMEPLAY, seed)["ideas"]]
    assert any("«No puede ser, me mató de un golpe»" in t for t in texts), texts
    assert any("¿Cómo se le gana a Malenia?" in t for t in texts), texts
    assert any("Malenia" in t and "«" not in t and "¿Cómo" not in t for t in texts), texts
    assert not any("este video" in t.lower() for t in texts), texts


def test_no_speech_and_a_meaningless_name_gives_no_made_up_ideas():
    r = titles.generate("VID_20251228_101010.mp4", "")
    assert r["speech"] is False and r["ideas"] == []


def test_a_good_name_without_speech_still_gives_ideas():
    r = titles.generate("Probé el iPhone 17 por 30 días", "")
    assert r["speech"] is False and r["ideas"]


def test_route_tells_when_the_range_was_not_listened_to_yet(client):
    aid = _asset("VID_20251228_101010.mp4")
    r = client.get(f"/api/assets/{aid}/hooks?start=0&end=30").get_json()
    assert r["listened"] is False and r["ideas"] == [] and r["speech"] is False


def test_listen_transcribes_only_the_clip_range_and_hooks_reuse_it(client, monkeypatch):
    from app import ai
    from conftest import wait_job
    calls = []

    def fake(path, start, seconds, upd, *language_and_model):
        calls.append((path, start, seconds))
        return GAMEPLAY
    monkeypatch.setattr(ai, "transcribe_range", fake)
    aid = _asset("VID_20251228_101010.mp4")
    job = client.post(f"/api/assets/{aid}/listen", json={"start": 10, "end": 400})
    assert job.status_code == 200
    done = wait_job(job.get_json()["job_id"], 30)
    assert done["status"] == "done", done
    assert calls == [("x.mp4", 10.0, 180.0)]          # at most the first 180 s of the range
    r = client.get(f"/api/assets/{aid}/hooks?start=10&end=400").get_json()
    assert r["listened"] is True and r["speech"] is True and "Malenia" in r["text"]
    assert r["topic"].lower() == "cueva del dragón" and r["ideas"]
    again = client.get(f"/api/assets/{aid}/hooks?start=10&end=400&seed=1").get_json()
    assert again["ideas"] and len(calls) == 1          # "Más ideas" does not listen again


def test_a_range_with_transcript_counts_as_listened(client):
    aid = _asset(segs=[(0, 4000, "No puede ser, es increíble.")])
    assert client.get(f"/api/assets/{aid}/hooks?start=0&end=10").get_json()["listened"] is True


@pytest.mark.parametrize("body, msg", [
    ({"start": -1, "end": 10}, "tramo"),
    ({"start": 10, "end": 5}, "tramo"),
    ({"start": "a", "end": 5}, "inicio"),
])
def test_listen_rejects_bad_ranges(client, body, msg):
    aid = _asset()
    r = client.post(f"/api/assets/{aid}/listen", json=body)
    assert r.status_code == 400 and msg in r.get_json()["error"].lower()


STREAM = ("Hola gente, bienvenidos al stream. Hoy jugamos Minecraft hardcore. En Minecraft hardcore si morís se termina todo. "
          "¡No lo puedo creer, encontré diamantes! ¿Ustedes qué harían con los diamantes?")


@pytest.mark.parametrize("name", ["stream.mp4", "Gameplay 3.mp4", "directo", "Clip 2", "Grabación de pantalla 2025-12-28"])
def test_a_generic_name_gives_way_to_what_is_said_keeping_its_capitals(name):
    assert titles.analyze(name, STREAM)["topic"] == "Minecraft hardcore"


@pytest.mark.parametrize("asked, used", [("medium", "base"), ("small", "base"), ("tiny", "tiny"), (None, "base")])
def test_listen_uses_a_light_whisper_model_so_it_stays_fast(client, monkeypatch, asked, used):
    from app import ai
    from conftest import wait_job
    seen = []
    monkeypatch.setattr(ai, "transcribe_range", lambda p, s, n, u, lang=None, model=None: seen.append(model) or "")
    aid = _asset()
    job = client.post(f"/api/assets/{aid}/listen", json={"start": 0, "end": 30, "model": asked}).get_json()
    assert wait_job(job["job_id"], 30)["status"] == "done" and seen == [used]


# ---------- "¿De qué trata este clip?" when nothing is said (smart-titles S4) ----------

def test_hooks_build_ideas_from_what_the_user_says_the_clip_is_about(client):
    aid = _asset("VID_20251228_101010.mp4")
    r = client.get(f"/api/assets/{aid}/hooks?start=0&end=30&about=pelea con Malenia").get_json()
    assert r["ideas"] and r["topic"] == "pelea con Malenia"
    assert all("pelea con malenia" in i["text"].lower() for i in r["ideas"]), r["ideas"]
    texts = [i["text"] for i in r["ideas"]]
    assert any("la pelea con Malenia" in t for t in texts), texts
    assert not any(re.search(r"compr|estafa|vale la pena|cuesta", t, re.I) for t in texts), texts


def test_what_is_said_still_counts_next_to_the_description(client):
    aid = _asset("VID_20251228_101010.mp4", segs=[(0, 4000, GAMEPLAY)])
    r = client.get(f"/api/assets/{aid}/hooks?start=0&end=10&about=jefe final").get_json()
    texts = [i["text"] for i in r["ideas"]]
    assert r["topic"] == "jefe final" and any("Malenia" in t or "«" in t for t in texts), texts


def test_a_blank_description_is_ignored_and_a_long_one_is_rejected(client):
    aid = _asset("VID_20251228_101010.mp4")
    assert client.get(f"/api/assets/{aid}/hooks?about=%20%20").get_json()["ideas"] == []
    r = client.get(f"/api/assets/{aid}/hooks?about=" + "a" * 81)
    assert r.status_code == 400 and "80" in r.get_json()["error"]


def test_a_description_without_a_known_gender_gets_the_usual_article():
    texts = [i["text"] for i in titles.generate("jefe final", "", described=True)["ideas"]]
    assert any("el jefe final" in t for t in texts), texts
