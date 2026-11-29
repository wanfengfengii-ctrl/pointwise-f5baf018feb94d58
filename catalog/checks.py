from dataclasses import dataclass

from catalog.recordings import Recording, parse_recordings
from catalog.segments import Segment, parse_segments


class InvalidDraft(ValueError):
    pass


@dataclass(frozen=True)
class DraftManifest:
    segments: tuple[Segment, ...]
    recordings: tuple[Recording, ...]

    @property
    def segment_ids(self):
        return tuple(segment.id for segment in self.segments)

    def to_dict(self):
        return {
            'segments': [segment.to_dict() for segment in self.segments],
            'recordings': [recording.to_dict() for recording in self.recordings],
        }


def validate_manifest(payload):
    try:
        if not isinstance(payload, dict):
            raise ValueError('a manifest must be an object')
        segments = parse_segments(payload.get('segments'))
        recordings = parse_recordings(payload.get('recordings'))
        known = {segment.id for segment in segments}
        for recording in recordings:
            unknown = sorted(set(recording.segments) - known)
            if unknown:
                raise ValueError(f'{recording.id}: unknown covered segments {unknown}')
    except ValueError as error:
        raise InvalidDraft(str(error)) from error
    return DraftManifest(segments, recordings)
