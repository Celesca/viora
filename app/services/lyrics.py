from __future__ import annotations

import re
import unicodedata

from ..models import LyricLine, LyricsDocument, Syllable

_THAI_RE = re.compile(r"[\u0E00-\u0E7F]")
_TOKEN_RE = re.compile(r"[A-Za-z]+(?:['-][A-Za-z]+)*|[0-9]+|[\u0E00-\u0E7F]+")


def normalize_text(text: str) -> str:
    normalized = unicodedata.normalize("NFC", text)
    normalized = normalized.replace("\ufeff", "").replace("\u200b", "")
    normalized = re.sub(r"[ \t]+", " ", normalized)
    return normalized.strip()


def _language(token: str) -> str:
    return "th" if _THAI_RE.search(token) else "en"


def _fallback_thai_clusters(token: str) -> list[str]:
    """Return Thai syllable-like clusters when the dictionary syllabifier fails.

    Uses pythainlp's dependency-free TCC segmenter first, then a conservative
    character-cluster heuristic as a last resort so output is never garbage.
    """
    try:
        from pythainlp.tokenize import tcc

        cluster = [item for item in tcc.segment(token) if item.strip()]
        if cluster:
            # TCC can oversplit a leading vowel (e.g. "เธอ" -> "เธ","อ");
        # reattach an isolated vowel to the preceding cluster.
            merged: list[str] = []
            for part in cluster:
                if (
                    merged
                    and len(part) == 1
                    and part in "ะามาวาย" or (
                        len(part) <= 2 and all(c in "เอแโอใไ" for c in part)
                    )
                ):
                    merged[-1] += part
                else:
                    merged.append(part)
            if merged:
                return merged
    except (ImportError, LookupError, OSError, ValueError):
        pass
    clusters: list[str] = []
    current = ""
    combining_categories = {"Mn", "Mc", "Me"}
    for char in token:
        category = unicodedata.category(char)
        if not current or category in combining_categories or char in "เแโใไ":
            current += char
        else:
            clusters.append(current)
            current = char
    if current:
        clusters.append(current)
    return clusters


def _thai_syllables(token: str) -> list[str]:
    try:
        from pythainlp.tokenize import syllable_tokenize

        result = [item for item in syllable_tokenize(token) if item.strip()]
        if result:
            return result
    except (ImportError, LookupError, OSError, ValueError):
        pass
    return _fallback_thai_clusters(token)


class LyricsProcessor:
    def process(self, raw_lyrics: str) -> LyricsDocument:
        lines: list[LyricLine] = []
        for raw_line in raw_lyrics.splitlines():
            display = normalize_text(raw_line)
            if not display:
                continue
            syllables: list[Syllable] = []
            for match in _TOKEN_RE.finditer(display):
                token = match.group(0)
                language = _language(token)
                units = _thai_syllables(token) if language == "th" else [token]
                syllables.extend(
                    Syllable(text=unit, normalized=normalize_text(unit).lower(), language=language)
                    for unit in units
                )
            if not syllables:
                continue
            lines.append(
                LyricLine(
                    index=len(lines),
                    display_text=display,
                    normalized_text="".join(item.normalized for item in syllables),
                    syllables=syllables,
                )
            )
        if not lines:
            raise ValueError("lyrics must contain at least one non-empty lyric line")
        return LyricsDocument(lines=lines)
