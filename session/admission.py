from edition.coverage import has_exact_cover


def eligible_recordings(snapshot, target, remaining):
    remaining = frozenset(remaining)
    recordings = snapshot.manifest.recordings
    for recording in recordings:
        coverage = frozenset(recording.segments)
        if target in coverage and coverage <= remaining:
            if has_exact_cover(remaining - coverage, recordings):
                yield recording


def choose_recording(snapshot, target, remaining):
    return min(
        eligible_recordings(snapshot, target, remaining),
        key=lambda recording: (recording.duration_ms, recording.id),
        default=None,
    )
