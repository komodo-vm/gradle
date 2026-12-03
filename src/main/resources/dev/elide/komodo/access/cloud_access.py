"""Adapted from komodo-vm/rules_komodo tools/komodo-credential-helper (Apache-2.0).
The device session and ticket cache are shared with the Bazel helper.
"""
import contextlib
import fcntl
import hashlib
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import secrets
import tempfile
import time
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request

AUTH = "https://auth.elide.cloud"
API = "https://api.elide.cloud"
STATE = Path.home() / ".config/elide/komodo-bazel"
PATH = re.compile(r"/v1/bundles/files/komodo/[0-9][0-9A-Za-z.-]*/(?:linux|macos)_(?:x86_64|aarch64)")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def post(url, body=b"", headers=None):
    request = Request(url, data=body, headers={"User-Agent": "Elide-Komodo-Gradle/1", **(headers or {})}, method="POST")
    with build_opener(NoRedirect()).open(request, timeout=15) as response:
        return json.loads(response.read(65536))


def exchange(**fields):
    return post(AUTH + "/token", urlencode(dict(client="cli", **fields)).encode())


@contextlib.contextmanager
def locked():
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (STATE / "lock").open("a") as lock:
        deadline = time.monotonic() + 5
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise TimeoutError("Session lock timed out.")
                time.sleep(0.05)
        yield


def write_private(path, value):
    with tempfile.NamedTemporaryFile(dir=STATE, mode="w", delete=False) as f:
        pending = Path(f.name)
        try:
            json.dump(value, f)
            f.flush()
            os.fsync(f.fileno())
            os.replace(pending, path)
        finally:
            pending.unlink(missing_ok=True)


def ticket_response(result):
    ticket, = result["headers"]["Authorization"]
    match = re.fullmatch(r"Bearer ([0-9]{10})\.[0-9a-f]{64}\.[A-Za-z0-9_-]{43}", ticket)
    if not match:
        raise ValueError("Invalid artifact ticket.")
    expiry = datetime.fromisoformat(result["expires"].replace("Z", "+00:00"))
    if expiry.tzinfo is None:
        raise ValueError("Ticket expiry must include a time zone.")
    # Do not let a malformed response extend the signed ticket's cache lifetime.
    deadline = min(expiry.timestamp(), int(match[1])) - 60
    if deadline <= time.time():
        raise ValueError("Ticket expired.")
    return {"headers": {"Authorization": [ticket]},
            "expires": datetime.fromtimestamp(deadline, timezone.utc).isoformat().replace("+00:00", "Z")}


def save(tokens):
    state = dict(access=tokens["access_token"], refresh=tokens["refresh_token"],
                 expires=time.time() + tokens["expires_in"])
    write_private(STATE / "session", state)
    return state


def login():
    alphabet = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
    value = (int(time.time()*1000) << 80) | secrets.randbits(80)
    installation = "".join(alphabet[(value >> shift) & 31] for shift in range(125, -1, -5))
    grant = post(AUTH + "/device/authorize", json.dumps(dict(client="cli", installation_id=installation,
                 device_label="Komodo for Gradle")).encode(), {"Content-Type": "application/json"})
    print("Approve Komodo for Gradle in the licensed workspace:", grant["verification_uri_complete"], flush=True)
    deadline = time.monotonic() + grant["expires_in"]
    interval = grant["interval"]
    while time.monotonic() + interval < deadline:
        time.sleep(interval)
        try:
            tokens = exchange(grant_type="urn:ietf:params:oauth:grant-type:device_code", device_code=grant["device_code"])
        except HTTPError as err:
            reason = json.loads(err.read(8192)).get("error")
            if reason == "slow_down":
                interval += 5
            elif reason != "authorization_pending":
                raise
            continue
        with locked():
            save(tokens)
            for cached in STATE.glob("ticket-*"):
                cached.unlink()
        print("Komodo for Gradle is activated.")
        return
    raise ValueError("Activation expired. Run login again.")


def allowed_uri(uri):
    target = urlsplit(uri)
    return ((target.scheme, target.netloc) == ("https", urlsplit(API).netloc)
            and not target.query and not target.fragment and PATH.fullmatch(target.path) is not None)


def get(uri):
    if not allowed_uri(uri):
        return {"headers": {}}
    cache = STATE / ("ticket-" + hashlib.sha256(uri.encode()).hexdigest())
    with locked():
        try:
            cached = json.loads(cache.read_text())
            # Cached response retains the original server expiry; safety skew
            # is computed afresh rather than subtracted on every invocation.
            return ticket_response(cached)
        except (OSError, KeyError, ValueError, TypeError):
            pass
        session = json.loads((STATE / "session").read_text())
        if time.time() + 30 >= session["expires"]:
            session = save(exchange(grant_type="refresh_token", refresh_token=session["refresh"]))
        result = post(uri, headers={"Authorization": "Bearer " + session["access"]})
        response = ticket_response(result)
        write_private(cache, result)
        return response



def timed_out(_signum, _frame):
    raise TimeoutError("Credential exchange timed out.")
