"""Deterministic full-document inference tests; no checkpoints or downloads."""

from threading import Lock
from types import SimpleNamespace

import numpy as np
import pytest

from app.services.ner_model import MAX_LENGTH, TOKEN_RE, SkillExtractor, SkillSpan

CAPACITY = MAX_LENGTH - 2


class FakeTokenizer:
    bos_token_id = cls_token_id = 0
    eos_token_id = sep_token_id = 2

    def __init__(self, pieces):
        self.pieces = pieces
        self.vocab = {}
        self.next_id = 10

    def encode(self, word, add_special_tokens=False):
        assert not add_special_tokens
        if word not in self.vocab:
            count = self.pieces.get(word, 1)
            self.vocab[word] = tuple(range(self.next_id, self.next_id + count))
            self.next_id += count
        return self.vocab[word]


@pytest.fixture(params=["onnx", "transformers"])
def make_extractor(request):
    """Exercise the real backend adapters with fake model logits."""
    def make(labels=None, pieces=None, rule=None, continuation_label=0):
        extractor = SkillExtractor.__new__(SkillExtractor)
        extractor.backend = request.param
        extractor.tokenizer = FakeTokenizer(pieces or {})
        extractor._word_cache = {}
        extractor._cache_lock = Lock()
        extractor.id2label = {0: "O", 1: "B-SKILL", 2: "I-SKILL"}
        calls = []

        def predict(input_ids, attention_mask):
            ids = input_ids[0].tolist()
            assert len(ids) <= MAX_LENGTH
            assert ids[0] == 0 and ids[-1] == 2
            assert attention_mask[0].tolist() == [1] * len(ids)
            calls.append(ids)
            assert len(calls) < 100, "window iteration failed to advance"
            token_labels = {}
            for word, tokens in extractor.tokenizer.vocab.items():
                if tokens:
                    token_labels[tokens[0]] = (labels or {}).get(word, 0)
                    token_labels.update({token: continuation_label for token in tokens[1:]})
            predictions = [token_labels.get(token, 0) for token in ids]
            if rule is not None:
                predictions = rule(ids, predictions, extractor.tokenizer.vocab)
            logits = np.zeros((1, len(ids), 3), dtype=np.float32)
            for index, prediction in enumerate(predictions):
                logits[0, index, prediction] = 1
            return logits

        if request.param == "onnx":
            extractor.input_names = {"input_ids", "attention_mask"}
            extractor.session = SimpleNamespace(
                run=lambda outputs, feeds: [predict(**feeds)]
            )
        else:
            import torch

            extractor.torch = torch
            extractor.model = lambda **feeds: SimpleNamespace(
                logits=torch.from_numpy(predict(**feeds))
            )
        return extractor, calls

    return make


def expected_occurrences(text, skill):
    spans = []
    start = 0
    while (start := text.find(skill, start)) >= 0:
        spans.append(SkillSpan(skill, start, start + len(skill)))
        start += len(skill)
    return spans


def test_short_input_keeps_exact_inference_and_grouping(make_extractor):
    extractor, calls = make_extractor(
        labels={"Python": 1, "CI/CD.": 1, "Spring": 1, "Boot": 1},
        pieces={"Python": 3, "và": 2, "Boot": 2},
    )
    text = "Python và CI/CD. cùng Spring Boot"
    words, ids, mask, word_ids = extractor._tokenize(text)
    assert words == [match.group() for match in TOKEN_RE.finditer(text)]
    assert mask == [1] * len(ids)
    assert word_ids[:4] == [-1, 0, 0, 0]
    assert extractor.extract(text) == [
        *expected_occurrences(text, "Python"),
        *expected_occurrences(text, "CI/CD"),
        *expected_occurrences(text, "Spring Boot"),
    ]
    assert calls == [ids]


def test_exact_maximum_uses_one_window(make_extractor):
    extractor, calls = make_extractor(labels={"Python": 1})
    text = " ".join(["filler"] * (CAPACITY - 1) + ["Python"])
    assert extractor.extract(text) == expected_occurrences(text, "Python")
    assert len(calls) == 1
    assert len(calls[0]) == MAX_LENGTH


def test_tail_skill_after_more_than_two_windows(make_extractor):
    extractor, calls = make_extractor(labels={"Kubernetes": 1})
    text = " ".join(["filler"] * (4 * CAPACITY + 15) + ["Kubernetes"])
    words, ids, _, word_ids = extractor._tokenize(text)
    assert len(ids) == len(words) + 2 > 2 * MAX_LENGTH
    assert word_ids[-2] == len(words) - 1
    assert extractor.extract(text) == expected_occurrences(text, "Kubernetes")
    assert len(calls) > 2


def test_boundary_multiword_skill_prefers_complete_context(make_extractor):
    def require_whole_phrase(ids, predictions, vocab):
        phrase = vocab["machine"] + vocab["learning"]
        if not all(token in ids for token in phrase):
            return [0 if token in phrase else pred for token, pred in zip(ids, predictions)]
        return predictions

    extractor, calls = make_extractor(
        labels={"machine": 1, "learning": 2},
        pieces={"machine": 3, "learning": 2},
        rule=require_whole_phrase,
    )
    text = " ".join(["filler"] * (CAPACITY - 3) + ["machine", "learning"] + ["filler"] * CAPACITY)
    assert extractor.extract(text) == expected_occurrences(text, "machine learning")
    vocab = extractor.tokenizer.vocab
    assert all(token in calls[0] for token in vocab["machine"])
    assert vocab["learning"][0] not in calls[0]
    assert any(all(token in ids for token in vocab["machine"] + vocab["learning"]) for ids in calls)


def test_word_boundary_alignment_and_first_subword_only(make_extractor):
    extractor, calls = make_extractor(
        labels={"Python": 1}, pieces={"Python": 4, "filler": 3}, continuation_label=1
    )
    text = " ".join(["filler"] * (CAPACITY // 3 - 1) + ["Python"] + ["filler"] * CAPACITY)
    assert extractor.extract(text) == expected_occurrences(text, "Python")
    vocab = extractor.tokenizer.vocab
    for ids in calls:
        for tokens in vocab.values():
            if any(token in ids for token in tokens):
                assert all(token in ids for token in tokens)


def test_overlap_uses_context_not_last_prediction(make_extractor):
    def corrupt_edge(ids, predictions, vocab):
        token = vocab["Python"][0]
        if token in ids:
            position = ids.index(token)
            predictions[position] = 1 if min(position - 1, len(ids) - position - 2) >= 10 else 0
        return predictions

    extractor, calls = make_extractor(rule=corrupt_edge)
    # Center of the first window, but first payload token in the next window.
    text = " ".join(["filler"] * (CAPACITY // 2) + ["Python"] + ["filler"] * (2 * CAPACITY))
    assert extractor.extract(text) == expected_occurrences(text, "Python")
    token = extractor.tokenizer.vocab["Python"][0]
    assert calls[1][1] == token


def test_repeated_skills_keep_distinct_ordered_offsets_without_overlap_duplicates(make_extractor):
    extractor, calls = make_extractor(labels={"Python": 1})
    words = ["filler"] * (3 * CAPACITY)
    for index in (CAPACITY // 2 + 10, CAPACITY + 10, 3 * CAPACITY - 1):
        words[index] = "Python"
    text = " ".join(words)
    expected = expected_occurrences(text, "Python")
    assert len(expected) == 3
    assert extractor.extract(text) == expected
    token = extractor.tokenizer.vocab["Python"][0]
    assert sum(ids.count(token) for ids in calls) > len(expected)


def test_original_codepoint_offsets_with_whitespace_and_non_bmp(make_extractor):
    extractor, _ = make_extractor(labels={"Python": 1, "Docker": 1})
    text = " \t\n\U0001f680 Python\r\n" + "filler " * (3 * CAPACITY) + "\U0001f9e0\tDocker"
    spans = extractor.extract(text)
    assert spans == expected_occurrences(text, "Python") + expected_occurrences(text, "Docker")
    assert spans[0].start == 5  # Python codepoints, not UTF-16 units or UTF-8 bytes
    assert all(text[span.start:span.end] == span.skill for span in spans)


def test_oversized_single_word_advances_and_covers_all_tokens(make_extractor):
    huge = "x" * (3 * CAPACITY + 17)
    extractor, calls = make_extractor(
        labels={huge: 1, "Docker": 1}, pieces={huge: len(huge)}, continuation_label=2
    )
    text = "prefix " + huge + " filler Docker"
    assert extractor.extract(text) == expected_occurrences(text, huge) + expected_occurrences(text, "Docker")
    vocab = extractor.tokenizer.vocab
    seen = {token for ids in calls for token in ids[1:-1]}
    assert seen == {token for tokens in vocab.values() for token in tokens}
    assert 3 < len(calls) < 10


def test_empty_text_does_not_invoke_model(make_extractor):
    extractor, calls = make_extractor()
    assert extractor.extract(" \t\r\n") == []
    assert calls == []


def test_word_cache_is_bounded_without_changing_tokens(make_extractor, monkeypatch):
    from app.services import ner_model

    monkeypatch.setattr(ner_model, "MAX_CACHED_WORDS", 2)
    extractor, _ = make_extractor()
    first = extractor._encode_word("Python")
    extractor._encode_word("Docker")
    extractor._encode_word("Kubernetes")
    assert len(extractor._word_cache) == 2
    assert "Python" not in extractor._word_cache
    assert extractor._encode_word("Python") == first


def test_oversized_words_do_not_fill_the_cache(make_extractor):
    extractor, _ = make_extractor(pieces={"huge": 100})
    assert len(extractor._encode_word("huge")) == 100
    assert "huge" not in extractor._word_cache
