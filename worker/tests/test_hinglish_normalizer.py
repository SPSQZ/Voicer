"""Tests for Hindi, English, and mixed-script Hinglish text normalization."""

from src.hinglish_normalizer import HinglishNormalizer


def test_pure_english_stays_english():
    norm = HinglishNormalizer()
    res = norm.normalize("Hey everyone, welcome back to the studio today!")
    assert res.detected_mode == "en"
    assert res.normalized_text == "Hey everyone, welcome back to the studio today!"
    assert len(res.segments) == 1
    assert res.segments[0].language_id == "en"


def test_pure_devanagari_hindi_preserved():
    norm = HinglishNormalizer()
    res = norm.normalize("नमस्ते दोस्तों, आज शाम को हमारी मीटिंग है।")
    assert res.detected_mode == "hi"
    assert "नमस्ते" in res.normalized_text
    assert len(res.segments) == 1
    assert res.segments[0].language_id == "hi"


def test_roman_hinglish_splits_and_transliterates_hindi_only():
    norm = HinglishNormalizer()
    res = norm.normalize("bhai aaj ki meeting thoda late ho gayi hai, please check email")
    assert res.detected_mode == "hinglish"
    assert "भाई" in res.normalized_text
    assert "आज" in res.normalized_text
    assert "meeting" in res.normalized_text
    assert "please" in res.normalized_text
    assert "email" in res.normalized_text
    langs = [s.language_id for s in res.segments]
    assert "hi" in langs and "en" in langs


def test_pure_english_with_overlap_words_stays_english():
    norm = HinglishNormalizer()
    res = norm.normalize("Hey everyone, welcome back to the studio today! Do check it for me.")
    assert res.detected_mode == "en"
    assert res.normalized_text == "Hey everyone, welcome back to the studio today! Do check it for me."
    assert len(res.segments) == 1
    assert res.segments[0].language_id == "en"


def test_mixed_devanagari_and_english_sentence():
    norm = HinglishNormalizer()
    res = norm.normalize("अरे भाई, today's video audio sounds super crisp!")
    assert res.detected_mode == "hinglish"
    assert res.segments[0].language_id == "hi"
    assert any(s.language_id == "en" and "audio" in s.text and "crisp" in s.text for s in res.segments)
