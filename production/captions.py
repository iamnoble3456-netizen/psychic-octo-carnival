"""Word-by-word captions shared by every niche: which word of the caption on screen is being said right now.

The heard words come from faster-whisper (visemes.word_spans: (word, start, end) from the line's start). They are matched to the
script's words by order; when Whisper heard a different count (numbers, contractions) the index is stretched over the script.
"""


def offsets(pieces: list[str]) -> list[int]:
    """Index of the first script word of each caption piece."""
    out, n = [], 0
    for p in pieces:
        out.append(n)
        n += len(p.split())
    return out


def hot(spans: list, n_words: int, tl: float, pause: float = 0.25) -> tuple[int, float]:
    """(script word index, its start in s from the line's start) being said at tl; (-1, 0) in silence or before the first word."""
    if not spans or n_words <= 0:
        return -1, 0.0
    i = -1
    for k, (_, a, _) in enumerate(spans):
        if a <= tl:
            i = k
        else:
            break
    if i < 0 or tl > spans[i][2] + pause:
        return -1, 0.0
    wi = i if len(spans) == n_words else min(n_words - 1, round(i * (n_words - 1) / max(1, len(spans) - 1)))
    return wi, float(spans[i][1])


def in_piece(wi: int, piece_idx: int, pieces: list[str]) -> int:
    """The script word index wi as an index inside piece `piece_idx`, or -1 when that word is in another piece."""
    if wi < 0 or not (0 <= piece_idx < len(pieces)):
        return -1
    j = wi - offsets(pieces)[piece_idx]
    return j if 0 <= j < len(pieces[piece_idx].split()) else -1
