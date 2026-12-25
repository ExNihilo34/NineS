"""NineS 4.4.0: the phrasebook. A sentence is translated once and kept with its sound; what the model garbles is left out."""
import json

import pytest

from services import phrases
from tests.unit.test_v300_desk import _desk, ask, make_world

ROW = {"said": "Thank you", "local": "Obrigado", "sound": "oh-bree-GAH-doo", "tip": ""}


@pytest.fixture()
def book(tmp_path):
    phrases.enable(tmp_path)
    yield tmp_path
    phrases.disable()


def put(*rows, code="PT"):
    return phrases.add(list(rows), "Portugal", code, "Portuguese", "pt")


def test_the_same_sentence_is_kept_once_per_country(book):
    put(ROW)
    put({**ROW, "said": "thank  you!", "local": "Muito obrigado"})
    assert [p["local"] for p in phrases.book()] == ["Muito obrigado"]
    put(ROW, code="BR")
    assert len(phrases.book()) == 2
    assert phrases.known("THANK YOU", "pt")["local"] == "Muito obrigado" and phrases.known("Thank you", "JP") is None


def test_a_sound_stays_with_its_words_and_goes_when_they_change(book):
    (row,) = put(ROW)
    assert phrases.sound(row["id"]) is None and not phrases.book()[0]["heard"]
    phrases.keep_sound(row["id"], b"mp3")
    put(ROW)
    assert phrases.sound(row["id"]) == b"mp3" and phrases.book()[0]["heard"]
    put({**ROW, "local": "Obrigada"})
    assert phrases.sound(row["id"]) is None, "the old sound would say the old words"
    assert phrases.sound("../../secret") is None


def test_out_and_back(book):
    (row,) = put(ROW)
    phrases.drop(row["id"])
    assert phrases.book() == []
    assert phrases.restore()["local"] == "Obrigado" and len(phrases.book()) == 1
    for wrong in (phrases.restore, lambda: phrases.drop("nothing")):
        with pytest.raises(phrases.PhraseError):
            wrong()


def test_nothing_is_written_when_off_or_when_the_file_is_broken(tmp_path):
    phrases.disable()
    with pytest.raises(phrases.PhraseError):
        put(ROW)
    file = tmp_path / "phrases.json"
    file.write_text("{ half", encoding="utf-8")
    phrases.enable(tmp_path)
    try:
        assert phrases.book() == []
        with pytest.raises(phrases.PhraseError):
            put(ROW)
        assert file.read_text(encoding="utf-8") == "{ half"
    finally:
        phrases.disable()


def test_only_whole_rows_of_the_answer_are_used():
    raw = "```json\n" + json.dumps({"language": "Portuguese", "phrases": [
        {"n": 2, "local": " Obrigado ", "sound": "x"}, {"n": 1, "local": ""}, {"n": 9, "local": "?"}, {"local": "?"}, "?", {"n": 2, "local": "again"}]}) + "\n```"
    assert phrases.read(raw, ["Hello", "Thank you"]) == ("Portuguese", [{"said": "Thank you", "local": "Obrigado", "sound": "x", "tip": ""}])
    for bad in ("", "Sorry, I can't.", "[1]", '{"phrases": 3}'):
        assert phrases.read(bad, ["Hello"])[1] == []


def test_the_window_asks_once_and_gets_the_book(tmp_path, monkeypatch):
    from services import desk as desk_module
    data = tmp_path / "data"
    data.mkdir()
    phrases.enable(data)
    try:
        world = make_world(tmp_path)
        desk, asked = _desk(world, data), []

        async def write(sentences, country):
            asked.append((sentences, country))
            return "Portuguese", [{"said": s, "local": "PT " + s, "sound": "", "tip": ""} for s in sentences]

        async def speak(text, lang):
            return b"mp3 " + lang.encode()
        monkeypatch.setattr(world.agent, "write_phrases", write)
        monkeypatch.setattr(desk_module, "synthesize_pronunciation_mp3", speak)
        first = ask(desk, "phrase", text="Hello", country="Portugal", code="PT")["data"]["phrase"]
        assert first["local"] == "PT Hello" and phrases.sound(first["id"]) == b"mp3 pt"
        assert ask(desk, "phrase", text="hello", country="Portugal", code="PT")["data"]["phrase"]["id"] == first["id"]
        assert len(asked) == 1, "a phrase in the book costs nothing"
        assert ask(desk, "phrase_essentials", country="Portugal", code="PT")["data"]["added"] == len(phrases.ESSENTIALS) - 1
        got = ask(desk, "phrases")["data"]
        assert len(got["phrases"]) == len(phrases.ESSENTIALS) and any(p["code"] == "PT" for p in got["places"])
        assert ask(desk, "phrase_sound", id=first["id"])["data"]["audio"]
        assert "English will do" in ask(desk, "phrase", text="Hello", country="Ireland", code="IE")["error"]
        assert "isn't in the book" in ask(desk, "phrase_drop", id="nothing")["error"]

        from desktop import saved                         # and all of it is there while NineS is off
        assert len(saved.answer(data, "phrases", {})["data"]["phrases"]) == len(phrases.ESSENTIALS)
        assert saved.answer(data, "phrase_sound", {"id": first["id"]})["data"]["audio"]
        assert saved.answer(data, "phrase_sound", {"id": "nothing"}) is None
    finally:
        phrases.disable()
