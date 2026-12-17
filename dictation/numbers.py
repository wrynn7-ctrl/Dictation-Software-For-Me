"""Writing spoken numbers as digits ("3") or Roman numerals ("III") instead of words.

The speech model decides for itself whether to write "three" or "3". This puts
every number the same way, and lets "word three" ask for the word itself.
"""
from __future__ import annotations

from .text import _edges, normalize

STYLES = ("auto", "digits", "roman")  # auto = leave numbers as the speech model wrote them

_SMALL = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
          "fifteen sixteen seventeen eighteen nineteen").split()
_TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
UNITS = {word: n for n, word in enumerate(_SMALL)}
TENS = {word: 20 + 10 * n for n, word in enumerate(_TENS)}
SCALES = {"thousand": 1_000, "million": 1_000_000, "billion": 1_000_000_000}
_ROMAN = ((1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"), (50, "L"),
          (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I"))
ROMAN_MAX = 3999
# A lone "one" next to these is a pronoun, not a count: "no one", "the one", "one of them".
_ONE_AFTER = set("no the this that which each any every another only some other same right wrong "
                 "new old good bad big small little last next first".split())
_ONE_BEFORE = {"of", "another", "who"}
_PLAIN_EDGES = set(".,;:!?()[]\"'“”‘’…")


def roman(n: int) -> str:
    out = ""
    for value, letters in _ROMAN:
        while n >= value:
            out += letters
            n -= value
    return out


def words(n: int) -> str:
    """7 -> "seven", 1250 -> "one thousand two hundred and fifty"."""
    if n < 20:
        return _SMALL[n]
    if n < 100:
        return _TENS[n // 10 - 2] + ("-" + _SMALL[n % 10] if n % 10 else "")
    if n < 1000:
        return _SMALL[n // 100] + " hundred" + (" and " + words(n % 100) if n % 100 else "")
    for name, scale in reversed(SCALES.items()):
        if n >= scale:
            rest = n % scale
            joiner = " and " if 0 < rest < 100 else " "
            return words(n // scale) + " " + name + (joiner + words(rest) if rest else "")
    return str(n)


def _parts(core: str) -> list[str] | None:
    """The number words in one token ("Twenty-three" -> ["twenty", "three"]), or None."""
    parts = core.lower().split("-")
    known = all(p in UNITS or p in TENS or p in SCALES or p == "hundred" for p in parts)
    return parts if core and known else None


def _digits(token: str) -> int | None:
    """The value of a token the model already wrote in digits ("25", "2,500."), or None."""
    lead, trail = _edges(token)
    core = token[len(lead):len(token) - len(trail)]
    if not core or not core.replace(",", "").isdigit() or not set(lead + trail) <= _PLAIN_EDGES:
        return None
    return int(core.replace(",", ""))


class _Reader:
    """Reads one whole number from a run of number words, one token at a time."""

    def __init__(self):
        self.total = self.current = 0
        self.last = None  # kind of the last word taken
        self.scale = None  # the last scale word taken; the next must be smaller

    def copy(self) -> "_Reader":
        other = _Reader()
        other.__dict__.update(self.__dict__)
        return other

    def take(self, word: str) -> bool:
        after_gap = self.last in (None, "hundred", "scale", "and", "a")
        if word in UNITS:
            n = UNITS[word]
            if n == 0:
                ok = self.last is None
            elif n < 10:
                ok = (after_gap and self.last != "a") or self.last == "tens"
            else:
                ok = after_gap and self.last != "a"
            if ok:
                self.current += n
                self.last = "zero" if n == 0 else "unit" if n < 10 else "teen"
            return ok
        if word in TENS:
            if not after_gap or self.last == "a":
                return False
            self.current += TENS[word]
            self.last = "tens"
            return True
        if word == "hundred":
            if self.last == "a":
                self.current = 1
            elif self.last not in ("unit", "teen", "tens") or not 0 < self.current < 100:
                return False
            self.current *= 100
            self.last = "hundred"
            return True
        if word in SCALES:
            if self.last == "a":
                self.current = 1
            if self.current == 0 or self.last == "zero" or (self.scale and SCALES[word] >= self.scale):
                return False
            self.total += self.current * SCALES[word]
            self.current, self.scale, self.last = 0, SCALES[word], "scale"
            return True
        return False

    @property
    def value(self) -> int:
        return self.total + self.current

    @property
    def complete(self) -> bool:
        return self.last not in (None, "and", "a")


def _read(tokens: list[str], i: int) -> tuple[int, int] | None:
    """A number written in words starting at tokens[i]: (value, tokens used), or None."""
    reader, n, best = _Reader(), 0, None
    while i + n < len(tokens):
        token = tokens[i + n]
        lead, trail = _edges(token)
        core = token[len(lead):len(token) - len(trail)].lower()
        if lead and n:
            break  # an opening bracket or quote starts something new
        attempt = reader.copy()
        if core == "a" and n == 0 and not trail:
            attempt.last = "a"  # "a hundred"
        elif core == "and" and reader.last in ("hundred", "scale") and not trail:
            attempt.last = "and"  # "one hundred and five"
        else:
            parts = _parts(core)
            if parts is None:
                break
            if not all(attempt.take(part) for part in parts):
                break  # a word did not fit: the number ended before this token
        reader, n = attempt, n + 1
        if reader.complete:
            best = (reader.value, n)
        if trail:
            break  # punctuation ends the number
    return best


def _number(tokens: list[str], i: int) -> tuple[str, int, int] | None:
    """The number starting at tokens[i]: (digits as text, tokens used, whole value or -1)."""
    found = _read(tokens, i)
    if found is None:
        return None
    value, n = found
    ended = bool(_edges(tokens[i + n - 1])[1])
    if not ended and value in (18, 19, 20):  # "nineteen ninety nine", "twenty twenty six": a year
        rest = _read(tokens, i + n)
        if rest and 10 <= rest[0] <= 99 and not _edges(tokens[i + n])[0]:
            return str(value * 100 + rest[0]), n + rest[1], value * 100 + rest[0]
    if not ended and i + n + 1 < len(tokens) and normalize(tokens[i + n]) == "point" and tokens[i + n].isalpha():
        decimals, j = "", i + n + 1  # "three point one four"
        while j < len(tokens):
            lead, trail = _edges(tokens[j])
            digit = UNITS.get(normalize(tokens[j]), 10)
            if digit > 9 or lead:
                break
            decimals += str(digit)
            j += 1
            if trail:
                break
        if decimals:
            return f"{value}.{decimals}", j - i, -1
    return str(value), n, value


def _is_pronoun(tokens: list[str], i: int) -> bool:
    """A lone "one" that is a word, not a count."""
    before = normalize(tokens[i - 1]) if i and not _edges(tokens[i - 1])[1] else ""
    after = normalize(tokens[i + 1]) if i + 1 < len(tokens) and not _edges(tokens[i])[1] else ""
    return before in _ONE_AFTER or after in _ONE_BEFORE


def convert(text: str, style: str = "digits", literal_word: str = "") -> str:
    """Write the numbers in `text` as digits or Roman numerals.

    After the literal word ("word three") the number is written as a word instead.
    """
    if style not in ("digits", "roman"):
        return text
    tokens, out, i = text.split(), [], 0
    literal = normalize(literal_word).split()
    k = len(literal)
    while i < len(tokens):
        # "word three" / "word 3": the word itself, and the escape word is dropped.
        if k and [normalize(t) for t in tokens[i:i + k]] == literal and not _edges(tokens[i + k - 1])[1]:
            j = i + k
            found = _number(tokens, j) if j < len(tokens) and not _edges(tokens[j])[0] else None
            written = _digits(tokens[j]) if j < len(tokens) and found is None else None
            if found or written is not None:
                lead, _ = _edges(tokens[i])
                if found:
                    spoken = tokens[j:j + found[1]]
                else:
                    _, trail = _edges(tokens[j])
                    spoken = [words(written) + trail]
                first = spoken[0]
                first = first[:1].upper() + first[1:] if tokens[i][len(lead):len(lead) + 1].isupper() else first.lower()
                out.extend([lead + first] + spoken[1:])
                i = j + len(spoken) if found else j + 1
                continue
        found = _number(tokens, i)
        if found and not (found[1] == 1 and normalize(tokens[i]) == "one" and _is_pronoun(tokens, i)):
            digits, n, value = found
            lead, _ = _edges(tokens[i])
            _, trail = _edges(tokens[i + n - 1])
            if style == "digits":
                out.append(lead + digits + trail)
            elif 1 <= value <= ROMAN_MAX:
                out.append(lead + roman(value) + trail)
            elif value > ROMAN_MAX:
                out.append(lead + digits + trail)  # too big for Roman numerals
            else:
                out.extend(tokens[i:i + n])  # zero and decimals have no Roman form
            i += n
            continue
        value = _digits(tokens[i]) if style == "roman" else None
        if value is not None and 1 <= value <= ROMAN_MAX:
            lead, trail = _edges(tokens[i])
            out.append(lead + roman(value) + trail)
        else:
            out.append(tokens[i])
        i += 1
    return " ".join(out)


def also_heard(rules: dict[str, str], style: str) -> dict[str, str]:
    """Trigger phrases that contain a number, so they still match once the number has been
    rewritten ("note three" must also match "note 3")."""
    if style not in ("digits", "roman"):
        return rules
    out = {}
    for phrase, typed in rules.items():
        heard = [normalize(part) for part in phrase.split("|") if normalize(part)]
        extra = [alt for alt in (normalize(convert(h, style)) for h in heard) if alt and alt not in heard]
        out[" | ".join(heard + extra) if extra else phrase] = typed
    return out
