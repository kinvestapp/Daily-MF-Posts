"""Weekly money quiz (agent_v2/quiz.py) and its pipeline hook."""
import json

import pytest

from agent_v2 import compliance, quiz

BANK = quiz.load_bank()


def test_every_quiz_in_the_bank_is_valid_and_clean(monkeypatch):
    monkeypatch.setenv("FLAG_FUND_RULES_ALL_CONTENT", "1")
    ids = [q["id"] for q in BANK["quizzes"]]
    assert len(ids) == len(set(ids)) >= 8
    assert {q["type"] for q in BANK["quizzes"]} == set(quiz.TYPES)
    for q in BANK["quizzes"]:
        assert quiz.validate(q) == [], q["id"]


def test_no_prizes_or_contests():
    text = json.dumps(BANK["quizzes"]).lower()
    for word in ("prize", "win ", "voucher", "contest", "giveaway", "tag 3"):
        assert word not in text, word


@pytest.mark.parametrize("bad, msg", [
    ({"type": "poll"}, "type"),
    ({"options": ["one"]}, "2 to 4 options"),
    ({"options": ["one", "two", "three"], "answer": "D"}, "answer letter"),
    ({"caption": "No question here."}, "caption"),
])
def test_malformed_quizzes_are_refused(bad, msg):
    q = {**BANK["quizzes"][0], **bad}
    with pytest.raises(ValueError, match=msg):
        quiz.validate(q)


def test_banned_language_in_any_field_is_caught(monkeypatch):
    monkeypatch.setenv("FLAG_FUND_RULES_ALL_CONTENT", "1")
    q = {**BANK["quizzes"][0], "options": ["Guaranteed returns", "B", "C", "D"]}
    assert quiz.validate(q)
    q = {**BANK["quizzes"][1], "why": "Past performance says it will do well."}
    assert quiz.validate(q)


def test_post_shape_answer_and_slice():
    q = next(x for x in BANK["quizzes"] if x["type"] == "mcq")
    post = quiz.to_post(q)
    assert [s["kind"] for s in post["slides"]] == ["quiz", "answer"]
    assert post["slides"][1]["answer"].startswith(q["answer"] + ". ")
    assert post["slice"] == "quiz" and post["quiz_id"] == q["id"] and "?" in post["caption"]
    assert not compliance.lint_text(post["caption"])
    flags = quiz.to_post(next(x for x in BANK["quizzes"] if x["type"] == "flags"))
    assert flags["slides"][1]["answer"] in ("Red flag", "Green flag")


def test_quiz_day_and_rotation(tmp_path, monkeypatch):
    assert quiz.is_quiz_day("2026-12-23", BANK)        # a Wednesday
    assert not quiz.is_quiz_day("2026-12-22", BANK)
    monkeypatch.setattr(quiz, "POSTS", tmp_path)
    first = quiz.next_quiz(bank=BANK)
    (tmp_path / "2026-12-23.json").write_text(json.dumps({"quiz_id": first["quiz_id"]}))
    second = quiz.next_quiz(bank=BANK)
    assert second["quiz_id"] != first["quiz_id"]
    assert quiz.next_quiz(exclude_date="2026-12-23", bank=BANK)["quiz_id"] == first["quiz_id"]   # same-day re-run


def test_flag_is_registered_with_a_rollback():
    flags = json.loads((quiz.ROOT / "config" / "flags.json").read_text())
    assert isinstance(flags["weekly_quiz"], bool)
    changes = json.loads((quiz.ROOT / "data" / "changes.json").read_text())["changes"]
    c = next(x for x in changes if x["flag"] == "weekly_quiz")
    assert c["rollback"] and c["status"] in ("off", "evaluating", "kept")


def test_render_html_has_every_answer_and_the_legal_footer():
    from agent_v2 import render
    for q in BANK["quizzes"]:
        post = quiz.to_post(q)
        qh = render.slide_html(post["slides"][0], 0, 2)
        ah = render.slide_html(post["slides"][1], 1, 2)
        assert "Comment your answer" in qh and "ARN-366802" in qh and "ARN-366802" in ah
        assert render.FOOTER_RISK in ah
        for o in q.get("options") or []:
            assert render.esc(o) in qh
