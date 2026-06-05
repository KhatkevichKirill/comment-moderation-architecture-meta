from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Protocol


ALLOWED_LABELS = frozenset({"harmful", "mild-negative", "positive", "neutral", "question"})

_WORD_RE = re.compile(r"[a-z0-9']+")

_HARMFUL_WORDS = frozenset(
    {
        "scam",
        "fraud",
        "fake",
        "spam",
        "steal",
        "stolen",
        "theft",
        "illegal",
        "lawsuit",
        "boycott",
        "hate",
        "trash",
        "garbage",
        "awful",
        "worst",
    }
)

_MILD_NEGATIVE_WORDS = frozenset(
    {
        "bad",
        "slow",
        "broken",
        "expensive",
        "confusing",
        "annoying",
        "disappointed",
        "problem",
        "issue",
    }
)

_POSITIVE_WORDS = frozenset(
    {
        "love",
        "great",
        "excellent",
        "amazing",
        "helpful",
        "thanks",
        "thank",
        "recommend",
        "good",
    }
)

_QUESTION_STARTERS = frozenset({"how", "what", "when", "why", "where", "who", "which"})
_QUESTION_PHRASES = ("can you", "do you", "does this", "is this", "will this")


@dataclass(frozen=True)
class CommentInput:
    comment_id: int
    body: str
    platform: str
    source_key: str
    ext_comment_id: str


@dataclass(frozen=True)
class ClassifierResult:
    comment_id: int
    label: str
    confidence: float | None
    model_name: str
    prompt_version: str
    raw_response: str


class Classifier(Protocol):
    def classify_batch(self, comments: list[CommentInput]) -> list[ClassifierResult]:
        """Return one result per input comment."""


class RuleClassifier:
    model_name = "rules-v1"
    prompt_version = "rules-v1"

    def classify_batch(self, comments: list[CommentInput]) -> list[ClassifierResult]:
        return [self._classify_one(comment) for comment in comments]

    def _classify_one(self, comment: CommentInput) -> ClassifierResult:
        text = (comment.body or "").lower()
        words = set(_WORD_RE.findall(text))

        if words & _HARMFUL_WORDS:
            label, confidence = "harmful", 0.95
        elif words & _MILD_NEGATIVE_WORDS:
            label, confidence = "mild-negative", 0.80
        elif words & _POSITIVE_WORDS:
            label, confidence = "positive", 0.90
        elif text.rstrip().endswith("?") or words & _QUESTION_STARTERS or any(
            phrase in text for phrase in _QUESTION_PHRASES
        ):
            label, confidence = "question", 0.85
        else:
            label, confidence = "neutral", 0.70

        return ClassifierResult(
            comment_id=comment.comment_id,
            label=label,
            confidence=confidence,
            model_name=self.model_name,
            prompt_version=self.prompt_version,
            raw_response=json.dumps({"classifier": self.model_name, "label": label}),
        )
