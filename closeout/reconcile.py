from collections import Counter


class IncompletePlayback(ValueError):
    pass


def reconcile_history(listening_round, confirmed, actual):
    ordered = tuple(sorted(actual, key=lambda record: record.sequence))
    if any(record.round_id != listening_round.round_id or record.edition_id != listening_round.edition_id
           for record in ordered):
        raise IncompletePlayback('playback belongs to a different round or edition')
    if len({record.sequence for record in ordered}) != len(ordered):
        raise IncompletePlayback('playback sequences are not unique')
    coverage = Counter(segment for record in ordered for segment in record.segments)
    if coverage != Counter(listening_round.required_segments):
        raise IncompletePlayback('actual playback does not cover every required segment exactly once')
    if ordered != tuple(sorted(confirmed, key=lambda record: record.sequence)):
        raise IncompletePlayback('actual playback differs from confirmed requests')
    return ordered
