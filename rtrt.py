"""Minimal client for the RTRT.me public tracking API (standard library only)."""

import json
import os
import re
import secrets
import ssl
import urllib.parse
import urllib.request

BASE = "https://api.rtrt.me"
HERE = os.path.dirname(os.path.abspath(__file__))
TOKEN_PATH = os.path.join(HERE, ".rtrt_token")


def _ssl_context():
    """
    python.org builds ship without a CA bundle, so the default context fails
    verification. Prefer certifi, then the system bundle, then the default.
    """
    try:
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        pass
    for path in ("/etc/ssl/cert.pem", "/private/etc/ssl/cert.pem"):
        if os.path.exists(path):
            return ssl.create_default_context(cafile=path)
    return ssl.create_default_context()


SSL_CTX = _ssl_context()


def get_token():
    """
    RTRT's web tracker uses a client-generated device ID as its API token, so we
    mint our own on first run rather than sharing one. Kept out of git.
    """
    if os.path.exists(TOKEN_PATH):
        with open(TOKEN_PATH) as f:
            tok = f.read().strip()
        if tok:
            return tok
    tok = secrets.token_hex(10).upper()
    with open(TOKEN_PATH, "w") as f:
        f.write(tok)
    return tok


def parse_tracker_url(url):
    """
    'https://track.rtrt.me/e/SOME-EVENT#/tracker/ABCD1234/focus'
        -> ('SOME-EVENT', 'ABCD1234')
    """
    event = re.search(r"/e/([A-Za-z0-9_\-]+)", url or "")
    pid = re.search(r"/tracker/([A-Za-z0-9_\-]+)", url or "")
    return (event.group(1) if event else None, pid.group(1) if pid else None)


class RTRTError(Exception):
    pass


class RTRT:
    def __init__(self, event, appid, token=None, timeout=15):
        self.event = event
        self.auth = {"appid": appid, "token": token or get_token()}
        self.timeout = timeout

    def _get(self, path, **params):
        q = dict(self.auth)
        q.update({k: v for k, v in params.items() if v is not None})
        url = "%s/events/%s%s?%s" % (BASE, self.event, path, urllib.parse.urlencode(q))
        req = urllib.request.Request(url, headers={"User-Agent": "race-notifier/1.0"})
        with urllib.request.urlopen(req, timeout=self.timeout, context=SSL_CTX) as r:
            data = json.loads(r.read().decode("utf-8"))
        if isinstance(data, dict) and "error" in data:
            err = data["error"]
            # "no_results" is normal before the runner has crossed anything.
            if err.get("type") == "no_results":
                return {"list": []}
            raise RTRTError("%s: %s" % (err.get("type"), err.get("msg")))
        return data

    def conf(self):
        return self._get("/conf")

    def profile(self, pid):
        rows = self._get("/profiles/%s" % pid).get("list", [])
        if not rows:
            raise RTRTError("no runner found for tracking ID %s" % pid)
        return rows[0]

    def splits(self, pid, max_rows=100):
        return self._get("/profiles/%s/splits" % pid, max=max_rows).get("list", [])


def course_points(conf, course):
    """Ordered, published timing mats for one course, from the event config."""
    pts = []
    for p in conf.get("vconf", {}).get("pointorder", []):
        if p.get("course") != course or p.get("publish") != "1":
            continue
        pts.append(
            {
                "name": p.get("name"),
                "label": p.get("label"),
                "miles": float(p.get("miles") or 0),
                "is_start": p.get("isStart") == "1",
                "is_finish": p.get("isFinish") == "1",
            }
        )
    pts.sort(key=lambda p: p["miles"])
    return pts


def course_distance(conf, course):
    seg = conf.get("vconf", {}).get("seginfo", {}).get("segments", {}).get(course) or []
    if seg:
        return float(seg[-1].get("to_miles") or 0)
    return 0.0


def start_times(conf):
    """Scheduled start clock time per course, e.g. {'marathon': '05:15:00 PDT'}."""
    out = {}
    for cat in conf.get("conf", {}).get("categories", []):
        c, st = cat.get("course"), cat.get("startTime")
        if c and st and c not in out:
            out[c] = st
    return out
