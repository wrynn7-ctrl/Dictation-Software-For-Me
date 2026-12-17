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
    "open quote": '"',
    "close quote": '"',
    "open paren": "(",
    "close paren": ")",
}
_TRAILING = ",.;:!?…"
# Voice command -> default phrase. Said on its own, the phrase is obeyed, not typed.
DEFAULT_VOICE_COMMANDS = {
    "scratch": "scratch that",  # delete the last phrase typed
    "sleep": "go to sleep",  # keep listening but type nothing until woken
    "wake": "wake up",
    "stop": "stop listening",  # close the microphone
    "correct": "correct that",  # open a box to fix the last phrase
    "add_word": "add word",  # open a box to teach a new word
}

_NO_SPACE_BEFORE = set(",.;:!?)]}\n")
_NO_SPACE_AFTER = set("([{\n")
_DASHES = {"-", "–", "—"}
# A symbol whose phrase starts with one of these hugs the next / previous word,
# so "open quote" and "close quote" can both type the same " character.
_OPENING_WORDS = {"open", "opening", "begin", "start", "left"}
_CLOSING_WORDS = {"close", "closing", "end", "right"}


_JOIN = "\x00"  # private marker: no space after this token


def _hugs(phrase_words: tuple[str, ...], symbol: str) -> tuple[bool, bool]:
    """(no space before, no space after) for a symbol typed in place of a phrase."""
    is_symbol = not any(c.isalnum() for c in symbol)
    before = symbol[:1] in _NO_SPACE_BEFORE or (is_symbol and phrase_words[0] in _CLOSING_WORDS)
    after = symbol[-1:] in _NO_SPACE_AFTER or (is_symbol and phrase_words[0] in _OPENING_WORDS)
    return before, after

# Shown to the speech model so it writes punctuation words out instead of symbols.
SPOKEN_PROMPT = "hello comma this is a test full stop new line is it working question mark"


def normalize(phrase: str) -> str:
    """Lower-case words only, for comparing what was heard with a command phrase."""
    kept = "".join(c if c.isalnum() or c in "' " else " " for c in phrase.lower())
    return " ".join(kept.split())


def alternatives(phrase: str) -> list[str]:
    """'liza | lies uh' -> ['liza', 'lies uh']: every way a phrase may be heard."""
    return [heard for part in phrase.split("|") if (heard := normalize(part))]


def match_command(transcript: str, commands: dict[str, str], prefix: str = "") -> str | None:
    """Return the voice command if the whole phrase is exactly its trigger.

    With a prefix (e.g. "computer"), only "computer scratch that" counts.
    """
    heard = normalize(transcript)
    if heard:
        for action, phrase in commands.items():
            if any(heard == normalize(f"{prefix} {alt}") for alt in alternatives(phrase)):
                return action
    return None


def _edges(token: str) -> tuple[str, str]:
    """Punctuation before the first and after the last letter or digit of a token."""
    first = next((i for i, c in enumerate(token) if c.isalnum()), len(token))
    last = next((i for i in range(len(token) - 1, -1, -1) if token[i].isalnum()), -1)
    return token[:first], token[last + 1:]


def replace_phrases(text: str, rules: dict[str, str]) -> str:
    """Replace each occurrence of a rule's phrase (as heard) with its text.

    Matching ignores capitals and punctuation and only matches whole words.
    Serves both "heard as X, write Y" rules and shortcut phrases.
    """
    table = {alt: written for heard, written in rules.items() if written for alt in alternatives(heard)}
    if not table:
        return text
    longest = max(len(key.split()) for key in table)
    tokens, out, i = text.split(), [], 0
    while i < len(tokens):
        for n in range(min(longest, len(tokens) - i), 0, -1):  # longest phrase first
            heard = " ".join(filter(None, (normalize(t) for t in tokens[i:i + n])))
            written = table.get(heard)
            if written is not None:
                break
        if written is None:
            out.append(tokens[i])
            i += 1
            continue
        lead, _ = _edges(tokens[i])
        _, trail = _edges(tokens[i + n - 1])
        if written[-1] in _TRAILING:  # the replacement brings its own punctuation
            trail = trail.lstrip(_TRAILING)
        sentence_start = i == 0 or out[-1][-1] in ".!?"
        was_capital = tokens[i][len(lead):len(lead) + 1].isupper()
        if sentence_start and was_capital and written[0].islower():
            written = written[0].upper() + written[1:]
        out.append(lead + written + trail)
        i += n
    return " ".join(out)


def derive_rule(heard_text: str, corrected_text: str) -> tuple[str, str] | None:
    """If a correction changed one run of words, return (heard, written) for it."""
    import difflib

    old, new = heard_text.split(), corrected_text.split()
    changes = [op for op in difflib.SequenceMatcher(a=old, b=new, autojunk=False).get_opcodes() if op[0] != "equal"]
    if len(changes) != 1 or changes[0][0] != "replace":
        return None
    _, a1, a2, b1, b2 = changes[0]
    heard = normalize(" ".join(old[a1:a2]))
    written = " ".join(new[b1:b2])
    lead, trail = _edges(written)
    old_lead, old_trail = _edges(" ".join(old[a1:a2]))
    if trail and trail == old_trail:  # punctuation that was already there is not part of the fix
        written = written[:len(written) - len(trail)]
    if lead and lead == old_lead:
        written = written[len(lead):]
    if not heard or not written or heard == written:
        return None
    return heard, written


def prepare(transcript: str) -> str:
    """Automatic punctuation: type the model's text as is ('' if nothing usable)."""
    text = " ".join(transcript.split())
    if not text:
        return ""
    # Trailing space so the next phrase does not run into this one.
    return text + " "


SHORT_PHRASE_WORDS = 4


def drop_short_stop(transcript: str, max_words: int = SHORT_PHRASE_WORDS) -> str:
    """Remove the full stop the model puts after a phrase of a few words ("John Smith.").
    Capitals, question marks and longer sentences are left alone."""
    text = transcript.rstrip()
    if text.endswith(".") and not text.endswith("..") and 0 < len(text.split()) <= max_words:
        return text[:-1]
    return transcript


def _uncapitalize(word: str) -> str:
    """Undo a capital the model added only because it started a sentence."""
    if word == "I" or word.startswith("I'") or not word[1:].islower():
        return word  # "I", "I'm", acronyms, single letters
    return word[0].lower() + word[1:]


class Formatter:
    """Turns transcripts into text to type, remembering state between phrases."""

    def __init__(
        self,
        punctuation: str = "auto",
        commands: dict[str, str] | None = None,
        shortcuts: dict[str, str] | None = None,
        replacements: dict[str, str] | None = None,
        literal_word: str = "",
        numbers: str = "auto",
    ):
        from .numbers import also_heard

        self.punctuation = punctuation
        # "digits" or "roman": numbers are rewritten first, so every phrase that is listened
        # for must also be recognised with its numbers rewritten.
        self.numbers = numbers
        self._literal_word = literal_word
        self._shortcuts = also_heard(shortcuts or {}, numbers)
        self._replacements = also_heard(replacements or {}, numbers)
        commands = also_heard(DEFAULT_SPOKEN if commands is None else commands, numbers)
        # Said before a punctuation word, this types the word itself ("word comma" -> "comma").
        self._literal = tuple(normalize(literal_word).split())
        self._punctuation = {
            tuple(alt.split()): typed for phrase, typed in commands.items() if typed for alt in alternatives(phrase)
        }
        self._punctuation_words = set(self._punctuation)
        # Spoken mode: punctuation words and shortcut phrases are found in one pass.
        self._commands = {
            tuple(alt.split()): typed
            for phrase, typed in {**self._shortcuts, **commands}.items() if typed
            for alt in alternatives(phrase)
        }
        self._max_words = max(map(len, self._commands), default=1)
        self._capitalize_next = True

    def snapshot(self) -> bool:
        return self._capitalize_next

    def restore(self, snapshot: bool) -> None:
        """Go back to the state before a phrase that has since been deleted."""
        self._capitalize_next = snapshot

    def format(self, transcript: str) -> str:
        if self.numbers != "auto":
            from .numbers import convert

            transcript = convert(transcript, self.numbers, self._literal_word)
        if self.punctuation in ("auto", "both"):
            text = replace_phrases(" ".join(transcript.split()), self._replacements)
            text = replace_phrases(text, self._shortcuts)
            if self.punctuation == "both":
                return self._spoken_within_automatic(text)
            return text + " " if text else ""
        return self._spoken(transcript)

    def _spoken_within_automatic(self, text: str) -> str:
        """Keep the model's punctuation, and also obey punctuation words that were said."""
        tokens, out, capitalize, i = text.split(), [], False, 0
        longest = max(map(len, self._punctuation), default=1)
        k = len(self._literal)
        while i < len(tokens):
            symbol = None
            for n in range(min(longest, len(tokens) - i), 0, -1):
                heard = tuple(" ".join(filter(None, (normalize(t) for t in tokens[i:i + n]))).split())
                symbol = self._punctuation.get(heard)
                if symbol is not None:
                    break
            if symbol is not None and k and tuple(normalize(t) for t in out[-k:]) == self._literal:
                del out[-k:]  # "word comma": drop the escape word, keep "comma" as text
                symbol = None
                out.extend(tokens[i:i + n])
                i += n
                continue
            if symbol is None:
                token = tokens[i]
                if capitalize:
                    token = token[:1].upper() + token[1:]
                    capitalize = False
                out.append(token)
                i += 1
                continue
            before, after = _hugs(heard, symbol)
            if before and out:
                if symbol[0] in _TRAILING:  # spoken punctuation replaces the model's guess there
                    out[-1] = out[-1].rstrip(_TRAILING)
                out[-1] = out[-1].rstrip(_JOIN) + symbol
            else:
                out.append(symbol)
            if after:
                out[-1] += _JOIN
            capitalize = symbol.endswith((".", "?", "!", "\n\n"))
            i += n
        return "".join(token.rstrip(_JOIN) + ("" if token.endswith(_JOIN) else " ") for token in out)

    def _literal_escape(self, words: list[str], i: int) -> tuple[int, int]:
        """If the escape word is at `i` followed by a punctuation phrase, return
        (words to skip, words to type as plain text); otherwise (0, 0)."""
        k = len(self._literal)
        if not k or tuple(normalize(w) for w in words[i:i + k]) != self._literal:
            return 0, 0
        for n in range(min(self._max_words, len(words) - i - k), 0, -1):
            if tuple(normalize(w) for w in words[i + k:i + k + n]) in self._punctuation_words:
                return k, n
        return 0, 0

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
        words = replace_phrases(" ".join(words), self._replacements).split()

        # 2. Replace spoken punctuation and shortcut phrases, and build the text.
        out = ""
        i = plain_until = 0
        while i < len(words):
            if i >= plain_until:
                skip, n_plain = self._literal_escape(words, i)
                i += skip
                plain_until = i + n_plain
            for n in range(min(self._max_words, len(words) - i), 0, -1):  # longest phrase first
                symbol = self._commands.get(tuple(normalize(w) for w in words[i:i + n]))
                if symbol is not None:
                    break
            if i < plain_until:  # escaped: type these words as they are
                symbol = None
            if symbol is not None:
                before, after = _hugs(tuple(normalize(w) for w in words[i:i + n]), symbol)
                if before:
                    out = out.rstrip(" ")
                out += symbol + ("" if after else " ")
                if symbol.endswith((".", "?", "!", "\n\n")):
                    self._capitalize_next = True
                elif any(c.isalnum() for c in symbol):  # a shortcut's text counts as words
                    self._capitalize_next = False
                i += n
                continue
            word = words[i]
            if self._capitalize_next:
                word = word[0].upper() + word[1:]
                self._capitalize_next = False
            out += word + " "
            i += 1
        return out
