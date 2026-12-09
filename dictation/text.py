"""Clean-up applied to a transcript before it is typed."""
from __future__ import annotations

# Default spoken phrases -> what to type, used when punctuation is "spoken".
# Users edit their own copy in config.json ("spoken_commands").
DEFAULT_SPOKEN = {
    "comma": ",",
    "full stop": ".",
    "question mark": "?",
    "exclamation point": "!",
    "exclamation mark": "!",
    "colon": ":",
    "semicolon": ";",
    "new line": "\n",
    "new paragraph": "\n\n",
}
_TRAILING = ",.;:!?…"
# Voice command -> default phrase. Said on its own, the phrase is obeyed, not typed.
DEFAULT_VOICE_COMMANDS = {
    "scratch": "scratch that",  # delete the last phrase typed
    "sleep": "go to sleep",  # keep listening but type nothing until woken
    "wake": "wake up",
    "stop": "stop listening",  # close the microphone
}

_NO_SPACE_BEFORE = set(",.;:!?)]}\n")
_NO_SPACE_AFTER = set("([{\n")
_DASHES = {"-", "–", "—"}

# Shown to the speech model so it writes punctuation words out instead of symbols.
SPOKEN_PROMPT = "hello comma this is a test full stop new line is it working question mark"


def normalize(phrase: str) -> str:
    """Lower-case words only, for comparing what was heard with a command phrase."""
    kept = "".join(c if c.isalnum() or c in "' " else " " for c in phrase.lower())
    return " ".join(kept.split())


def match_command(transcript: str, commands: dict[str, str]) -> str | None:
    """Return the voice command if the whole phrase is exactly its trigger."""
    heard = normalize(transcript)
    if heard:
        for action, phrase in commands.items():
            if heard == normalize(phrase):
                return action
    return None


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

    def __init__(self, punctuation: str = "auto", commands: dict[str, str] | None = None):
        self.punctuation = punctuation
        commands = DEFAULT_SPOKEN if commands is None else commands
        self._commands = {tuple(phrase.lower().split()): typed for phrase, typed in commands.items() if phrase.strip()}
        self._max_words = max(map(len, self._commands), default=1)
        self._capitalize_next = True

    def snapshot(self) -> bool:
        return self._capitalize_next

    def restore(self, snapshot: bool) -> None:
        """Go back to the state before a phrase that has since been deleted."""
        self._capitalize_next = snapshot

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
            for n in range(min(self._max_words, len(words) - i), 0, -1):  # longest phrase first
                symbol = self._commands.get(tuple(w.lower() for w in words[i:i + n]))
                if symbol is not None:
                    break
            if symbol is not None:
                if symbol[:1] in _NO_SPACE_BEFORE:
                    out = out.rstrip(" ")
                out += symbol + ("" if symbol[-1:] in _NO_SPACE_AFTER else " ")
                if symbol.endswith((".", "?", "!", "\n\n")):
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
