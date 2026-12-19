"""Split a document into overlapping chunks."""


def chunk_text(text: str, size: int = 60, overlap: int = 15) -> list[str]:
    """Split text into chunks of at most `size` words.

    Each chunk repeats the last `overlap` words of the one before it, so a fact
    that falls on a boundary is still complete in at least one chunk.
    """
    if size < 1 or not 0 <= overlap < size:
        raise ValueError("size must be at least 1, and overlap must be from 0 to size - 1")

    words = text.split()
    step = size - overlap
    # Stopping at len - overlap avoids a last chunk that only repeats earlier words.
    starts = range(0, max(len(words) - overlap, min(len(words), 1)), step)
    return [" ".join(words[start : start + size]) for start in starts]
