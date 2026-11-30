from collections import Counter


class IncompletePlayback(ValueError):
    pass


def reconcile_history(listening_round, confirmed, actual, adopted=()):
    """Verify the round's actual sounds and return the signed closeout ordering.

    `confirmed` are ordinary played requests; `actual` is the terminal history with
    both ordinary and audition playbacks; `adopted` are the adopted audition records.
    Only ordinary plays and adopted auditions are counted toward the round.
    """
    adopted = tuple(adopted)
    ordinary = tuple(record for record in actual if record.kind == 'listen')
    audition_actual = {record.sequence: record for record in actual if record.kind == 'audition'}

    if ordinary != tuple(sorted(confirmed, key=lambda record: record.sequence)):
        raise IncompletePlayback('actual playback differs from confirmed requests')
    for record in adopted:
        sounded = audition_actual.get(record.sequence)
        if sounded is None or sounded.segments != record.segments or sounded.round_id != record.round_id:
            raise IncompletePlayback('adopted audition has no matching actual playback')

    ordered = tuple(sorted(ordinary + adopted, key=lambda record: record.sequence))
    if any(record.round_id != listening_round.round_id or record.edition_id != listening_round.edition_id
           for record in ordered):
        raise IncompletePlayback('playback belongs to a different round or edition')
    if len({record.sequence for record in ordered}) != len(ordered):
        raise IncompletePlayback('playback sequences are not unique')
    coverage = Counter(segment for record in ordered for segment in record.segments)
    if coverage != Counter(listening_round.required_segments):
        raise IncompletePlayback('actual playback does not cover every required segment exactly once')
    return ordered
