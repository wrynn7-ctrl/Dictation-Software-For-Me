"""Clean-up applied to a transcript before it is typed."""
from __future__ import annotations

# Spoken words -> what to type, used when punctuation is "spoken".
# Longer phrases are matched before shorter ones.
SPOKEN = {
    ("new", "paragraph"): "\n\n",
    ("new", "line"): "\n",
    ("newline",): "\n",
    ("question", "mark"): "?",
    ("exclamation", "mark"): "!",
    ("exclamation", "point"): "!",
    ("full", "stop"): ".",
    ("semi", "colon"): ";",
    ("semicolon",): ";",
    ("period",): ".",
    ("comma",): ",",
    ("colon",): ":",
}
_MAX_WORDS = max(len(k) for k in SPOKEN)
_TRAILING = ",.;:!?…"
_DASHES = {"-", "–", "—"}

# Shown to the speech model so it writes punctuation words out instead of symbols.
SPOKEN_PROMPT = "hello comma this is a test period new line is it working question mark"


def prepare(transcript: str) -> str:
    """Automatic punctuation: type the model's text as is ('' if nothing usable)."""
    text = " ".join(transcript.split())
    if not text:
        return ""
    # Trailing space so the next phrase does not run into this one.
    return text + " "


def _uncapitalize(word: str) -> str:
    """Undo a capital the model added only because it started a sentence."""
    if word == "I" or word.startswith("I'") or not word[1:].islower():
        return word  # "I", "I'm", acronyms, single letters
    return word[0].lower() + word[1:]


class Formatter:
    """Turns transcripts into text to type, remembering state between phrases."""

    def __init__(self, punctuation: str = "auto"):
        self.punctuation = punctuation
        self._capitalize_next = True

    def format(self, transcript: str) -> str:
        if self.punctuation == "auto":
            return prepare(transcript)
        return self._spoken(transcript)

    def _spoken(self, transcript: str) -> str:
        # 1. Drop the model's own punctuation and the capitals that came with it.
        words: list[str] = []
        sentence_start = True
        for raw in transcript.split():
            word = raw.rstrip(_TRAILING)
            if word and word not in _DASHES:
                words.append(_uncapitalize(word) if sentence_start else word)
                sentence_start = False
            if any(c in ".!?…" for c in raw[len(word):]):
                sentence_start = True

        # 2. Replace spoken punctuation and build the text.
        out = ""
        i = 0
        while i < len(words):
            for n in range(min(_MAX_WORDS, len(words) - i), 0, -1):
                symbol = SPOKEN.get(tuple(w.lower() for w in words[i:i + n]))
                if symbol:
                    break
            if symbol:
                out = out.rstrip(" ") + symbol + ("" if symbol.endswith("\n") else " ")
                if symbol in (".", "?", "!", "\n\n"):
                    self._capitalize_next = True
                i += n
                continue
            word = words[i]
            if self._capitalize_next:
                word = word[0].upper() + word[1:]
                self._capitalize_next = False
            out += word + " "
            i += 1
        return out
