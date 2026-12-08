import random
from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from octavia.audio.ctc import ctc_greedy
from octavia.pronunciation.align import align
from octavia.pronunciation.assess import assess
from octavia.pronunciation.bank import load_bank, words_of
from octavia.pronunciation.confusions import confusable_pairs, load_confusions, resolve_alias
from octavia.pronunciation.feedback import demo_text, render_feedback
from octavia.pronunciation.phones import (
    CANON,
    build_expected,
    equivalent,
    expand,
    heard_from_tokens,
)
from octavia.pronunciation.select import pick_sentence, sound_miss_rates

CONF = load_confusions()
PAIRS = confusable_pairs(CONF)

# espeak en-us output (verified), per word, stress kept.
G2P = {
    "i": "aɪ", "think": "θ ˈɪ ŋ k", "this": "ð ɪ s", "ship": "ʃ ˈɪ p", "is": "ɪ z",
    "full": "f ˈʊ l", "my": "m aɪ", "brother": "b ɹ ˈʌ ð ɚ", "worked": "w ˈɜː k t",
    "from": "f ɹ ʌ m", "home": "h ˈoʊ m", "he": "h iː", "has": "h ɐ z", "a": "ɐ",
    "huge": "h j ˈuː dʒ", "house": "h ˈaʊ s", "the": "ð ə", "river": "ɹ ˈɪ v ɚ",
    "singing": "s ˈɪ ŋ ɪ ŋ", "apple": "ˈæ p əl",
}  # fmt: skip


def run(text: str, heard: str, targets: tuple[str, ...] = (), **kw):
    words = words_of(text)
    exp = build_expected(text, words, [G2P[w.lower()].split() for w in words])
    h = heard_from_tokens([(t, 0.9, 0.0, 0.0) for t in heard.split()])
    ops = align([p.cls for p in exp.phones], [p.cls for p in h], PAIRS)
    return assess(exp, h, ops, CONF, targets=targets, **kw)


def keys(a) -> list[str]:
    return [i.confusion.key for i in a.issues]


# --- phones ----------------------------------------------------------------


def test_expand_strips_stress_and_splits_combos() -> None:
    assert expand("ˈɪ") == [("ɪ", "IH")]
    assert expand("ɪɹ") == [("ɪ", "IH"), ("ɹ", "R")]
    assert expand("ˈaɪɚ") == [("aɪ", "AY"), ("ɚ", "ER")]


def test_equivalences() -> None:
    assert equivalent("FLAP", "T") and equivalent("AX", "AE") and equivalent("IY_U", "IH")
    assert not equivalent("TH", "S") and not equivalent("IH", "IY") and not equivalent("AX", "T")


def test_every_confusion_class_is_known() -> None:
    classes = set(CANON.values())
    for c in CONF.values():
        assert c.expected <= classes and c.wrong <= classes, c.key
    assert resolve_alias("TH") == "th_voiceless" and resolve_alias("ship") == "ih_iy"
    assert resolve_alias("ae") == "ae" and resolve_alias("nope") is None


# --- alignment --------------------------------------------------------------


def test_align_substitution_not_del_plus_ins() -> None:
    ops = align(["AY", "TH", "IH", "NG", "K"], ["AY", "S", "IH", "NG", "K"], PAIRS)
    assert [o.kind for o in ops] == ["match", "sub", "match", "match", "match"]


def test_align_free_edges_and_inner_insertion() -> None:
    ops = align(["W", "ER", "K", "T"], ["AX", "M", "W", "ER", "K", "IH", "T", "OW"], PAIRS)
    edge = [o for o in ops if o.kind == "ins" and o.edge]
    inner = [o for o in ops if o.kind == "ins" and not o.edge]
    assert len(edge) == 3 and len(inner) == 1 and inner[0].after == 2
    assert align(["T"], [], PAIRS)[0].kind == "del"


# --- assessment -------------------------------------------------------------


def test_clean_reading_passes() -> None:
    a = run("I think this ship is full.", "aɪ θ ɪ ŋ k ð ɪ s ʃ ɪ p ɪ z f ʊ l", ("th_voiceless",))
    assert a.passed and a.issues == () and a.score == 1.0
    assert {c.sound for c in a.checks} >= {"th_voiceless", "th_voiced", "ih_iy", "uh_uw"}


def test_th_as_s_and_ship_sheep_are_reported_targets_first() -> None:
    a = run("I think this ship is full.", "aɪ s ɪ ŋ k ð ɪ s ʃ iː p ɪ z f ʊ l", ("ih_iy",))
    assert keys(a) == ["ih_iy", "th_voiceless"] and not a.passed
    assert a.issues[1].word == "think" and a.issues[1].heard == "s"


def test_unstressed_vowel_change_is_not_reported() -> None:
    a = run("this is", "ð ɪ s iː z")  # "is" unstressed: not a ship/sheep issue
    assert "ih_iy" not in keys(a)


def test_the_is_ignored_for_th_voiced() -> None:
    a = run("the river", "d ə ɹ ɪ v ɚ")
    assert "th_voiced" not in keys(a)


def test_french_r_and_dropped_h_and_extra_ed() -> None:
    assert keys(run("the river", "ð ə ʁ ɪ v ɚ")) == ["r_french"]
    assert "h_dropped" in keys(run("he has a huge house", "iː h æ z ɐ j uː dʒ aʊ s"))
    a = run("my brother worked from home", "m aɪ b ɹ ʌ ð ɚ w ɜː k ɪ d f ɹ ʌ m h oʊ m")
    assert keys(a)[0] == "ed_extra" and a.issues[0].word == "worked"


def test_added_h_and_ng_and_final_consonant() -> None:
    assert keys(run("apple", "h æ p ə l")) == ["h_added"]
    assert "ng" in keys(run("singing", "s ɪ ŋ ɪ n"))
    assert "final_cons" in keys(run("I think", "aɪ θ ɪ ŋ"))


def test_filters_low_confidence_and_unheard_words() -> None:
    a = run("I think", "aɪ s ɪ ŋ k", heard_words={"i"})  # Whisper didn't hear "think"
    assert a.issues == ()
    words = ["I", "think"]
    exp = build_expected("I think", words, [G2P[w.lower()].split() for w in words])
    h = heard_from_tokens(
        [("aɪ", 0.9, 0, 0), ("s", 0.3, 0, 0), ("ɪ", 0.9, 0, 0), ("ŋ", 0.9, 0, 0), ("k", 0.9, 0, 0)]
    )
    ops = align([p.cls for p in exp.phones], [p.cls for p in h], PAIRS)
    assert assess(exp, h, ops, CONF, min_confidence=0.5).issues == ()


def test_max_issues_and_one_per_sound() -> None:
    a = run("I think this ship is full.", "aɪ s ɪ ŋ k z ɪ s ʃ iː p ɪ z f uː l", max_issues=2)
    assert len(a.issues) == 2 and len(set(keys(a))) == 2


# --- feedback ---------------------------------------------------------------


def test_feedback_texts() -> None:
    a = run("I think", "aɪ s ɪ ŋ k")
    text = render_feedback(a, last_try=False)
    assert '🎯 "think"' in text and 'Like in "think" (not "sink").' in text and "🇫🇷" in text
    assert text.endswith("send it again?")
    assert demo_text(a.issues[0]) == "sink... think. think."
    ok = run("I think", "aɪ θ ɪ ŋ k")
    assert render_feedback(ok, last_try=False, variant=0).startswith("Nailed it!")


# --- CTC --------------------------------------------------------------------


def test_ctc_greedy_collapses_repeats_and_keeps_blank_separated() -> None:
    id2tok = {0: "<pad>", 1: "a", 2: "b"}
    frames = [1, 1, 0, 1, 2, 2, 0]
    logits = np.full((len(frames), 3), -5.0, dtype=np.float32)
    for t, k in enumerate(frames):
        logits[t, k] = 5.0
    out = ctc_greedy(logits, id2tok, 0, 0.02)
    assert [t for t, *_ in out] == ["a", "a", "b"]
    assert out[0][2] == 0.0 and abs(out[0][3] - 0.04) < 1e-9 and out[0][1] > 0.99
    assert ctc_greedy(np.zeros((0, 3), dtype=np.float32), id2tok, 0, 0.02) == []


# --- bank & selection -------------------------------------------------------


def test_bank_is_well_formed() -> None:
    bank = load_bank()
    assert len(bank) >= 30 and len({s.id for s in bank}) == len(bank)
    for s in bank:
        assert not any(ch.isdigit() for ch in s.text), s.id
        assert s.targets and all(t in CONF for t in s.targets), s.id
    assert set(CONF) <= {t for s in bank for t in s.targets}  # every sound can be drilled


def test_bank_phonemizes_with_real_espeak() -> None:
    from octavia.audio.g2p import EspeakG2P

    g2p = EspeakG2P()
    for s in load_bank():
        words = words_of(s.text)
        exp = build_expected(s.text, words, g2p.phonemize_words_sync(words))
        unknown = [p.symbol for p in exp.phones if p.cls.startswith("?")]
        assert not unknown, (s.id, unknown)
        sub_targets = [CONF[t] for t in s.targets if CONF[t].kind == "sub"]
        for c in sub_targets:
            assert any(p.cls in c.expected for p in exp.phones), (s.id, c.key)


def test_miss_rates_and_pick() -> None:
    now = datetime(2026, 12, 8, tzinfo=UTC)
    events = [("th_voiceless", False, now)] * 4 + [("ih_iy", True, now)] * 4
    events += [("ih_iy", False, now - timedelta(days=60))]  # old miss: almost forgotten
    rates = sound_miss_rates(events, now)
    assert rates["th_voiceless"] > 0.8 and rates["ih_iy"] < 0.2
    bank = load_bank()
    rng = random.Random(1)
    picked = pick_sentence(bank, rates, rng=rng, explore=0.0, prior_rate=0.0)
    assert "th_voiceless" in picked.targets
    req = pick_sentence(bank, rates, rng=rng, requested="ng", explore=0.0)
    assert "ng" in req.targets
    recent = [s.id for s in bank if "ng" in s.targets][:1]
    again = pick_sentence(bank, rates, rng=rng, requested="ng", recent_ids=recent)
    assert again.id not in recent


@pytest.mark.parametrize("text", ["I think this ship is full."])
def test_g2p_sentence_matches_expected(text: str) -> None:
    from octavia.audio.g2p import EspeakG2P

    words = words_of(text)
    assert EspeakG2P().phonemize_words_sync(words) == [G2P[w.lower()].split() for w in words]
