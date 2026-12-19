"""Weekly money quiz: a 2-slide carousel (question, then the answer) from content/quizzes.json.

The strongest pattern in the AMC benchmark (docs/amc-inspiration.md): posts that ask people to answer in the
comments got 6x to 62x the engagement of the same account's typical post. K-Invest runs them without prizes.

Slide 1 asks the question ("comment your answer, then swipe"); slide 2 gives the answer and one line on why.
Four formats: mcq (A to D), flags (Red flag / Green flag), truefalse, guess_word (three clues).

On the quiz weekday, and only while the flag weekly_quiz is on, the daily pipeline publishes the next unused
quiz in place of the queued carousel. Every quiz is linted with the same rules as every other post (banned
phrases, number examples, fund rules), on every field, before it can be used. Quiz posts carry
slice "quiz", so the learner keeps them out of the daily hook and theme statistics.
"""
import datetime
import glob
import json
from pathlib import Path

from .compliance import ILLUSTRATION, NUMBER_EXAMPLE, fund_rule_issues, lint_text

ROOT = Path(__file__).resolve().parent.parent
BANK = ROOT / "content" / "quizzes.json"
POSTS = ROOT / "public" / "posts_v2"
TYPES = ("mcq", "flags", "truefalse", "guess_word")
LETTERS = "ABCD"
LIMITS = {"question": 22, "statement": 18, "option": 9, "clue": 8, "why": 40}
HASHTAGS = "#MoneyQuiz #NammaChennai #Chennai #SIP #MoneyHabits #FinancialLiteracy #TamilNadu"


def load_bank(path=None):
    return json.loads(Path(path or BANK).read_text(encoding="utf-8"))


def _words(s):
    return len(str(s or "").split())


def answer_text(q):
    """The answer as shown on slide 2, e.g. 'B. Spreading money across different assets'."""
    if q["type"] == "mcq":
        i = LETTERS.index(q["answer"])
        return f"{q['answer']}. {q['options'][i]}"
    if q["type"] == "flags":
        return "Green flag" if q["answer"] == "green" else "Red flag"
    if q["type"] == "truefalse":
        return "True" if q["answer"] is True else "False"
    return q["answer"]


def texts(q):
    """Every piece of text a quiz shows or posts (for the linter)."""
    out = [q.get("question", ""), q.get("statement", ""), q.get("why", ""), q.get("caption", ""),
           answer_text(q) if q.get("type") in TYPES else ""]
    out += list(q.get("options") or []) + list(q.get("clues") or [])
    return [t for t in out if t]


def validate(q):
    """Raise ValueError for a malformed quiz; return the list of compliance issues (empty = clean)."""
    t = q.get("type")
    if t not in TYPES:
        raise ValueError(f"{q.get('id')}: type must be one of {TYPES}")
    if not q.get("id") or not q.get("why") or not q.get("caption"):
        raise ValueError(f"{q.get('id')}: id, why and caption are required")
    if "?" not in q["caption"]:
        raise ValueError(f"{q['id']}: caption must ask for a comment with a question")
    if t == "mcq":
        opts = q.get("options") or []
        if not 2 <= len(opts) <= 4 or q.get("answer") not in LETTERS[:len(opts)] or not q.get("question"):
            raise ValueError(f"{q['id']}: mcq needs a question, 2 to 4 options and an answer letter among them")
        if any(_words(o) > LIMITS["option"] for o in opts):
            raise ValueError(f"{q['id']}: an option is longer than {LIMITS['option']} words")
    elif t == "flags":
        if q.get("answer") not in ("red", "green") or not q.get("statement"):
            raise ValueError(f"{q['id']}: flags needs a statement and answer red or green")
    elif t == "truefalse":
        if not isinstance(q.get("answer"), bool) or not q.get("statement"):
            raise ValueError(f"{q['id']}: truefalse needs a statement and a true/false answer")
    else:
        clues = q.get("clues") or []
        if len(clues) != 3 or not q.get("answer") or any(_words(c) > LIMITS["clue"] for c in clues):
            raise ValueError(f"{q['id']}: guess_word needs 3 clues of at most {LIMITS['clue']} words and an answer")
    if _words(q.get("question")) > LIMITS["question"] or _words(q.get("statement")) > LIMITS["statement"]:
        raise ValueError(f"{q['id']}: question or statement too long")
    if _words(q["why"]) > LIMITS["why"]:
        raise ValueError(f"{q['id']}: why is longer than {LIMITS['why']} words")
    text = " \n".join(texts(q))
    issues = lint_text(text)
    if NUMBER_EXAMPLE.search(text) and not ILLUSTRATION.search(text):
        issues.append("number example without 'For illustration only'")
    issues += fund_rule_issues(text)
    return issues


def used_ids(exclude_date=None):
    ids = set()
    for f in glob.glob(str(POSTS / "*.json")):
        if exclude_date and Path(f).stem == exclude_date:
            continue
        try:
            qid = json.load(open(f, encoding="utf-8")).get("quiz_id")
        except (OSError, ValueError):
            continue
        if qid:
            ids.add(qid)
    return ids


def is_quiz_day(date_str, bank=None):
    day = (bank or load_bank())["weekday"]
    return datetime.date.fromisoformat(date_str).strftime("%A") == day


def to_post(q):
    """The quiz as a daily-pipeline post: two slides, caption, slice 'quiz'."""
    question = {"kind": "quiz", "kicker": "MONEY QUIZ", "type": q["type"], "question": q.get("question"),
                "statement": q.get("statement"), "options": q.get("options"), "clues": q.get("clues"),
                "letters": len(str(q["answer"]).replace(" ", "")) if q["type"] == "guess_word" else None,
                "prompt": "Comment your answer, then swipe"}
    answer = {"kind": "answer", "kicker": "ANSWER", "answer": answer_text(q), "why": q["why"],
              "verdict": q["answer"] if q["type"] == "flags" else None,
              "cta": "Save this. Quiz every week."}
    caption = f"{q['caption'].strip()}\n\n{HASHTAGS}"
    return {"hook": "quiz", "topic": q.get("topic") or q.get("question") or q.get("statement"),
            "segment": "chennai_tn", "lang": q.get("lang", "en"), "series": "MONEY QUIZ", "slice": "quiz",
            "quiz_id": q["id"], "slides": [question, answer], "caption": caption,
            "translation_en": q.get("translation_en", "")}


def next_quiz(exclude_date=None, bank=None):
    """The first unused, valid, clean quiz in the bank as a post, or None."""
    used = used_ids(exclude_date)
    for q in (bank or load_bank())["quizzes"]:
        if q.get("id") in used:
            continue
        try:
            issues = validate(q)
        except ValueError as e:
            print(f"[quiz] skipping {q.get('id')}: {e}")
            continue
        if issues:
            print(f"[quiz] skipping {q['id']}: compliance patterns matched: {issues}")
            continue
        return to_post(q)
    return None
