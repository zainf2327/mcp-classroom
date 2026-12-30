"""Short-lived, one-use previews bound to the account, action and payload."""
import hashlib
import json
import secrets
import threading
import time
from collections import OrderedDict

from .config import ClassroomError, settings

write_lock = threading.Lock()
_pending = OrderedDict()


def review(client, action, payload, token):
    # All operations using this store run under write_lock.
    if settings.CLASSROOM_READ_ONLY:
        raise ClassroomError("Writes and external processing are disabled in read-only mode.")
    details = {"action": action, "account": client.identity(), "details": payload}
    digest = hashlib.sha256(json.dumps(details, sort_keys=True, allow_nan=False).encode()).digest()
    now = time.monotonic()
    if token is not None:
        record = _pending.pop(token, None)
        if not record or now >= record[0] or record[1] != digest:
            raise ClassroomError("Preview expired, changed or already used. Request a new preview.")
        return None
    while _pending and (len(_pending) >= 128 or next(iter(_pending.values()))[0] <= now):
        _pending.popitem(last=False)
    token = secrets.token_urlsafe(24)
    _pending[token] = (now + 300, digest)
    return {"status": "preview", **details, "confirmation_token": token,
            "instruction": "Show the exact preview to the user. Repeat with this token only after approval.",
            "expires_in_seconds": 300}
