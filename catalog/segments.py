from dataclasses import dataclass

from common import text


@dataclass(frozen=True)
class Segment:
    id: str
    name: str

    def to_dict(self):
        return {'id': self.id, 'name': self.name}


def parse_segments(entries):
    if not isinstance(entries, list) or not entries:
        raise ValueError('segments must be a nonempty array')
    segments = []
    seen = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError('each segment must be an object')
        segment = Segment(text(entry.get('id'), 'segment id'), text(entry.get('name'), 'segment name'))
        if segment.id in seen:
            raise ValueError(f'duplicate segment {segment.id}')
        seen.add(segment.id)
        segments.append(segment)
    return tuple(segments)
