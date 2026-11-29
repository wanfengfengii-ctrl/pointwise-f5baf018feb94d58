from dataclasses import dataclass

from common import text


@dataclass(frozen=True)
class Recording:
    id: str
    duration_ms: int
    segments: tuple[str, ...]

    def to_dict(self):
        return {'id': self.id, 'duration_ms': self.duration_ms, 'segments': list(self.segments)}


def parse_recordings(entries):
    if not isinstance(entries, list):
        raise ValueError('recordings must be an array')
    recordings = []
    seen = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError('each recording must be an object')
        recording_id = text(entry.get('id'), 'recording id')
        if recording_id in seen:
            raise ValueError(f'duplicate recording {recording_id}')
        duration = entry.get('duration_ms')
        if type(duration) is not int or duration <= 0:
            raise ValueError(f'{recording_id}: duration_ms must be a positive integer')
        coverage = entry.get('segments')
        if not isinstance(coverage, list) or not coverage:
            raise ValueError(f'{recording_id}: segments must be a nonempty array')
        segments = tuple(text(segment, 'covered segment id') for segment in coverage)
        if len(set(segments)) != len(segments):
            raise ValueError(f'{recording_id}: duplicate covered segment')
        seen.add(recording_id)
        recordings.append(Recording(recording_id, duration, segments))
    return tuple(recordings)
