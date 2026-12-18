"""Short-lived user-bound approval challenges; not booking state."""

from secrets import token_hex
from threading import Lock
from time import monotonic


class ConflictConfirmations:
    def __init__(self):
        self.lock = Lock()
        self.pending = {}

    def issue(self, key):
        with self.lock:
            now = monotonic()
            self.pending = {k: v for k, v in self.pending.items() if v[0] > now}
            code = token_hex(4)
            self.pending[key] = (now + 600, code)
            return code

    def consume(self, key, code):
        with self.lock:
            entry = self.pending.get(key)
            if entry and entry[0] > monotonic() and entry[1] == code:
                del self.pending[key]
                return True
            return False


conflict_confirmations = ConflictConfirmations()
