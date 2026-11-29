from closeout.receipts import ReceiptStore
from common import database


class ReceiptNotFound(LookupError):
    pass


def read_receipt(db_path, round_id, request_id):
    with database(db_path) as connection:
        receipt = ReceiptStore(connection).get(round_id, request_id)
    if receipt is None:
        raise ReceiptNotFound(request_id)
    return receipt.to_dict()
