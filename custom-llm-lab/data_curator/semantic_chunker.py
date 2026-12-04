#!/usr/bin/env python3
"""Deterministic, source-preserving semantic text chunking.

The chunker returns source spans instead of only strings.  This makes it
possible for callers to retain provenance and to verify coverage.  Overlap is
bounded and never causes a chunk to exceed ``max_chars``.
"""

from __future__ import annotations

import re
from typing import Any


_SENTENCE_END = re.compile(r"[.!?。！？](?:[\"'»”’)]*)?(?=\s|$)")
_LIST_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+\S")


def _is_semantic_boundary(text: str, end: int) -> bool:
    """Return whether ``end`` closes a complete semantic unit.

    The boundary search also has a whitespace fallback so it can always make
    progress.  That fallback is useful for bounded chunking, but it is not a
    safe teaching-unit boundary: it may cut immediately before punctuation or
    in the middle of a sentence.  Callers use this bit to route such chunks to
    review instead of asserting that every window is complete.
    """

    if end >= len(text):
        return True
    if end <= 0:
        return False
    prefix = text[:end]
    if re.search(r"\n\s*\n$", prefix):
        return True
    trimmed = prefix.rstrip()
    if not trimmed:
        return False
    if re.search(r"[.!?。！？](?:[\"'»”’)]*)$", trimmed):
        return True
    # A complete list item without punctuation is still a usable boundary.
    # The chunker places the end immediately before the item's newline.
    if text[end : end + 1] == "\n":
        line_start = prefix.rfind("\n") + 1
        if _LIST_ITEM.match(prefix[line_start:end]):
            return True
    return False


def _boundary_positions(text: str, start: int, end: int) -> list[int]:
    """Return semantic end positions in ``[start, end]`` (exclusive)."""
    positions: set[int] = set()
    for match in re.finditer(r"\n\s*\n|\n", text[start:end]):
        positions.add(start + match.end())
    for match in _SENTENCE_END.finditer(text[start:end]):
        positions.add(start + match.end())
    # A list item is a useful boundary when it is followed by another item.
    for match in re.finditer(r"(?:^|\n)\s*(?:[-*+]|\d+[.)])\s+.*?(?=\n|$)", text[start:end]):
        positions.add(start + match.end())
    for match in re.finditer(r"\s+", text[start:end]):
        positions.add(start + match.start() + 1)
    return sorted(position for position in positions if start < position <= end)


def semantic_chunks(
    text: str,
    max_chars: int,
    overlap_chars: int = 0,
    *,
    min_chunk_chars: int | None = None,
) -> list[dict[str, Any]]:
    """Split text at semantic boundaries while retaining exact source spans.

    ``char_start``/``char_end`` refer to the original string and use the usual
    half-open convention.  Chunks contain exact slices, including whitespace;
    callers may present a trimmed view but can still audit complete coverage.
    """
    if max_chars <= 0:
        raise ValueError("max_chars must be positive")
    if overlap_chars < 0:
        raise ValueError("overlap_chars must not be negative")
    if not text:
        return []
    overlap = min(overlap_chars, max_chars - 1)
    minimum = min_chunk_chars or max(32, min(max_chars // 5, 256))
    chunks: list[dict[str, Any]] = []
    start = 0
    length = len(text)

    while start < length:
        hard_end = min(start + max_chars, length)
        if hard_end == length:
            end = hard_end
        else:
            boundaries = _boundary_positions(text, start, hard_end)
            preferred = [p for p in boundaries if p - start >= max(1, int(max_chars * 0.55))]
            safe_preferred = [
                p
                for p in preferred
                if p - start >= minimum and _is_semantic_boundary(text, p)
            ]
            if safe_preferred:
                preferred = safe_preferred
            # A boundary near the beginning of a window must not win merely
            # because no later boundary exists.  This happens with damaged
            # extraction output (for example a long NUL run): choosing the
            # last early newline creates a tiny first chunk, and overlap then
            # turns it into a sequence of near-identical sliding fragments.
            # Use the bounded hard end in that case and expose the unsafe
            # boundary through the existing ``boundary_safe`` marker.
            end = max(preferred or [hard_end])

            # Do not leave a tiny tail when an earlier semantic boundary can
            # produce a healthier final chunk without exceeding max_chars.
            remaining = length - end
            if remaining < minimum:
                target_end = length - minimum
                earlier = [
                    p for p in boundaries
                    if start + max(1, int(max_chars * 0.45)) <= p <= target_end
                ]
                if earlier:
                    end = max(earlier)

        if end <= start:
            end = min(start + max_chars, length)
        chunk = text[start:end]
        start_boundary_safe = _is_semantic_boundary(text, start) if start else True
        end_boundary_safe = _is_semantic_boundary(text, end)
        chunks.append(
            {
                "text": chunk,
                "char_start": start,
                "char_end": end,
                # ``boundary_safe`` is the complete teaching-unit invariant:
                # both ends must be semantic boundaries.  Keep the two
                # directional values as explicit evidence so overlap windows
                # cannot silently look standalone-safe.
                "start_boundary_safe": start_boundary_safe,
                "end_boundary_safe": end_boundary_safe,
                "boundary_safe": start_boundary_safe and end_boundary_safe,
                "overlap_chars": 0 if not chunks else max(0, chunks[-1]["char_end"] - start),
            }
        )
        if end >= length:
            break

        next_start = max(start + 1, end - overlap)
        # Never enter a word from the middle.  If no overlap remains after the
        # adjustment, starting at the boundary is still lossless.
        while next_start < end and next_start > 0 and not text[next_start - 1].isspace():
            next_start += 1
        start = min(next_start, end)

    total = len(chunks)
    for index, chunk in enumerate(chunks, start=1):
        chunk["chunk_index"] = index
        chunk["chunk_total"] = total
    return chunks
