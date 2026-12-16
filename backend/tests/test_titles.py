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
            assert t[0] in "¿¡" or t[0].isupper() or t[0].isdigit() or t[0] == "$" \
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
