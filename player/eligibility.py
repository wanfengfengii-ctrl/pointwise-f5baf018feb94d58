from dataclasses import asdict, dataclass, fields

from common import text
from edition.lookup import find_recording


class InvalidDelivery(ValueError):
    pass


@dataclass(frozen=True)
class Delivery:
    delivery_id: str
    round_id: str
    edition_id: str
    request_id: str
    target: str
    recording_id: str

    @classmethod
    def from_dict(cls, value):
        try:
            return cls(**{field.name: text(value.get(field.name), field.name) for field in fields(cls)})
        except ValueError as error:
            raise InvalidDelivery(str(error)) from error

    def to_dict(self):
        return asdict(self)


def authorized_recording(delivery, snapshot):
    if delivery.edition_id != snapshot.edition_id:
        raise InvalidDelivery('delivery edition does not match the snapshot')
    recording = find_recording(snapshot, delivery.recording_id)
    if recording is None or delivery.target not in recording.segments:
        raise InvalidDelivery('fixed recording does not contain the target in this edition')
    return recording
