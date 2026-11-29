from collections import defaultdict


def has_exact_cover(required, recordings):
    """Return whether disjoint whole recordings cover the required segment IDs."""
    required = frozenset(required)
    index = defaultdict(list)
    for recording in recordings:
        cover = frozenset(recording.segments)
        if cover <= required:
            for segment in cover:
                index[segment].append(cover)

    frontier = [required]
    seen = {required}
    while frontier:
        remaining = frontier.pop()
        if not remaining:
            return True
        # Every solution must cover this segment with exactly one recording.
        for cover in reversed(index[min(remaining)]):
            if cover <= remaining:
                next_remaining = remaining - cover
                if next_remaining not in seen:
                    seen.add(next_remaining)
                    frontier.append(next_remaining)
    return False
