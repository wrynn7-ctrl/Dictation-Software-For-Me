"""Clean-up applied to a transcript before it is typed."""
from __future__ import annotations


def prepare(transcript: str) -> str:
    """Return the text to type for one dictated phrase ('' if nothing usable)."""
    text = " ".join(transcript.split())
    if not text:
        return ""
    # Trailing space so the next phrase does not run into this one.
    return text + " "
