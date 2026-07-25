#!/usr/bin/env python3
"""
race-notifier — live race tracking to your family's group chat.

Polls the RTRT.me timing feed for one runner and sends a message every time
they cross a timing mat. Serves a small live dashboard so you can watch it work.

    python3 race_bot.py              # run (honours dry_run in config.json)
    python3 race_bot.py --live       # actually send
    python3 race_bot.py --preview    # print the messages it would send, exit
    python3 race_bot.py --test-send  # send one test message to everyone, exit
"""

import argparse
import datetime
import json
import os
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, HTTPServer

import messenger
import rtrt

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(HERE, "config.json")
STATE_PATH = os.path.join(HERE, "state.json")
LOG_PATH = os.path.join(HERE, "race_bot.log")


# ---------------------------------------------------------------- formatting

def fmt_elapsed(raw):
    """'01:34:09.56' -> '1:34:09';  '00:12:40.53' -> '12:40'."""
    if not raw:
        return ""
    parts = raw.split(".")[0].split(":")
    if len(parts) == 3:
        h, m, s = parts
        return ("%d:%s" % (int(m), s)) if int(h) == 0 else ("%d:%s:%s" % (int(h), m, s))
    return raw.split(".")[0]


def fmt_pace(raw):
    """'07:01 min/mile' -> '7:01/mi'."""
    if not raw:
        return ""
    val = raw.split()[0]
    unit = "/km" if "km" in raw else "/mi"
    return (val[1:] if val.startswith("0") else val) + unit


def parse_projection(etfp):
    """'FINISH-H1~01:34:10~8:04 am' -> ('1:34:10', '8:04 am')."""
    if not etfp or "~" not in etfp:
        return None, None
    bits = etfp.split("~")
    if len(bits) < 3:
        return None, None
    return fmt_elapsed(bits[1]), bits[2].strip()


def clean_tod(raw):
    """'7:13:43 am' -> '7:13 am'."""
    if not raw:
        return ""
    bits = raw.split()
    hms = bits[0].split(":")
    suffix = (" " + bits[1]) if len(bits) > 1 else ""
    return ("%s:%s%s" % (hms[0], hms[1], suffix)) if len(hms) == 3 else raw


# ------------------------------------------------------------------ the bot

class RaceBot:
    def __init__(self, cfg, force_live=False):
        self.cfg = cfg
        self.dry_run = cfg.get("dry_run", True) and not force_live

        event, pid = rtrt.parse_tracker_url(cfg.get("tracker_url", ""))
        self.event = cfg.get("event") or event
        self.pid = cfg.get("pid") or pid
        if not self.event or not self.pid:
            raise SystemExit(
                "Could not work out the event and runner ID.\n"
                "Set tracker_url in config.json to your race's tracking link, e.g.\n"
                "  https://track.rtrt.me/e/EVENT-CODE#/tracker/YOURPID/focus\n"
                "Or run: python3 setup.py"
            )

        self.recipients = [r for r in cfg.get("recipients", []) if r.get("id")]
        self.api = rtrt.RTRT(self.event, cfg.get("appid"), cfg.get("token"))
        self.lock = threading.Lock()
        self.state = self._load_state()
        self.runner = None
        self.points = []
        self.distance = 0.0
        self.start_time = ""
        self.status = "starting up"
        self.last_poll = None
        self.last_error = None
        self.splits = []

    # -- persistence -------------------------------------------------------
    def _load_state(self):
        if os.path.exists(STATE_PATH):
            try:
                with open(STATE_PATH) as f:
                    return json.load(f)
            except (ValueError, OSError):
                pass
        return {"announced": [], "sent": []}

    def _save_state(self):
        tmp = STATE_PATH + ".tmp"
        with open(tmp, "w") as f:
            json.dump(self.state, f, indent=2)
        os.replace(tmp, STATE_PATH)

    def log(self, msg):
        line = "[%s] %s" % (datetime.datetime.now().strftime("%H:%M:%S"), msg)
        print(line, flush=True)
        try:
            with open(LOG_PATH, "a") as f:
                f.write(line + "\n")
        except OSError:
            pass

    # -- setup -------------------------------------------------------------
    def bootstrap(self):
        conf = self.api.conf()
        self.runner = self.api.profile(self.pid)
        course = self.runner.get("course")
        self.points = rtrt.course_points(conf, course)
        self.distance = rtrt.course_distance(conf, course)
        self.start_time = rtrt.start_times(conf).get(course, "")
        self.log(
            "tracking %s (bib %s) — %s, %d mats over %.1f mi, scheduled start %s"
            % (
                self.runner.get("name"),
                self.runner.get("bib"),
                self.runner.get("race"),
                len(self.points),
                self.distance,
                self.start_time or "unknown",
            )
        )
        if not self.recipients:
            self.log("WARNING: no recipients configured — nothing will be sent.")
        else:
            self.log(
                "recipients: %s"
                % ", ".join(r.get("label") or r.get("id") for r in self.recipients)
            )
        self.log("mode: %s" % ("DRY RUN (nothing will be sent)" if self.dry_run else "LIVE"))

    def point_meta(self, name):
        for p in self.points:
            if p["name"] == name:
                return p
        return {"name": name, "label": name, "miles": 0.0, "is_start": False, "is_finish": False}

    def first_name(self):
        return (
            self.cfg.get("runner_first_name")
            or (self.runner or {}).get("fname")
            or "Your runner"
        )

    # -- message text ------------------------------------------------------
    def compose(self, split):
        first = self.first_name()
        meta = self.point_meta(split.get("point"))
        tod = clean_tod(split.get("timeOfDay"))
        elapsed = fmt_elapsed(split.get("time"))
        pace = fmt_pace(split.get("pace") or "")
        avg = fmt_pace(split.get("paceAvg") or "")
        proj_time, proj_clock = parse_projection(split.get("etfp"))
        link = self.cfg.get("tracker_url", "")

        if meta["is_start"]:
            lines = ["🏁 They're off! %s crossed the start line at %s." % (first, tod)]
            if self.cfg.get("include_tracker_link") and link:
                lines.append("Follow along: %s" % link)
            return "\n".join(lines)

        if meta["is_finish"]:
            return "\n".join(
                [
                    "🎉 FINISHED! %s crossed the line at %s." % (first, tod),
                    "Official time: %s%s" % (elapsed, (" · %s avg" % avg) if avg else ""),
                    "%.1f miles done. 🥳" % self.distance,
                ]
            )

        miles = meta["miles"]
        remaining = max(self.distance - miles, 0)
        lines = ["📍 %s just passed %s (%.1f mi) at %s." % (first, meta["label"], miles, tod)]
        body = "⏱ %s elapsed" % elapsed
        if pace:
            body += " · %s for this stretch" % pace
        if avg:
            body += " · %s overall" % avg
        lines.append(body)
        if proj_clock:
            lines.append("🎯 On pace to finish around %s (%s)" % (proj_clock, proj_time))
        if remaining > 0.05:
            lines.append("➡️ %.1f miles to go" % remaining)
        return "\n".join(lines)

    # -- sending -----------------------------------------------------------
    def deliver(self, text):
        """Send to every recipient. Returns (all_ok, [per-recipient results])."""
        results, all_ok = [], True
        for r in self.recipients:
            label = r.get("label") or r.get("id")
            if self.dry_run:
                results.append({"to": label, "ok": True, "error": None})
                continue
            try:
                messenger.send(r, text)
                results.append({"to": label, "ok": True, "error": None})
            except messenger.SendError as e:
                all_ok = False
                results.append({"to": label, "ok": False, "error": str(e)})
                self.log("SEND FAILED to %s: %s" % (label, e))
        return all_ok, results

    # -- polling -----------------------------------------------------------
    def poll_once(self):
        splits = self.api.splits(self.pid)
        splits.sort(key=lambda s: float(s.get("epochTime") or 0))
        with self.lock:
            self.splits = splits
            self.last_poll = datetime.datetime.now()
            self.last_error = None
        return [s for s in splits if s.get("point") not in self.state["announced"]]

    def handle(self, split):
        name = split.get("point")
        meta = self.point_meta(name)
        if meta["is_start"] and not self.cfg.get("send_start_message", True):
            self.state["announced"].append(name)
            self._save_state()
            return
        if meta["is_finish"] and not self.cfg.get("send_finish_message", True):
            self.state["announced"].append(name)
            self._save_state()
            return

        text = self.compose(split)
        if self.dry_run:
            self.log("DRY RUN — would send for %s:\n%s\n" % (name, text))
        ok, results = self.deliver(text)
        if not self.dry_run and ok:
            self.log("sent update for %s to %d recipient(s)" % (name, len(results)))

        # Only mark announced once everyone got it, so a transient failure retries.
        if ok:
            self.state["announced"].append(name)
        with self.lock:
            self.state["sent"].append(
                {
                    "point": name,
                    "label": meta["label"],
                    "at": datetime.datetime.now().isoformat(timespec="seconds"),
                    "text": text,
                    "ok": ok,
                    "results": results,
                    "dry_run": self.dry_run,
                }
            )
        self._save_state()

    def run(self):
        interval = int(self.cfg.get("poll_seconds", 20))
        idle_interval = int(self.cfg.get("idle_poll_seconds", 60))
        finish_names = {p["name"] for p in self.points if p["is_finish"]}
        while True:
            try:
                for split in self.poll_once():
                    self.handle(split)
                done = finish_names & set(self.state["announced"])
                with self.lock:
                    self.status = (
                        "finished" if done else ("on course" if self.splits else "waiting for the start")
                    )
                if done:
                    self.log("finish recorded — notifier is done. 🎉")
                    return
            except Exception as e:  # never let the loop die mid-race
                with self.lock:
                    self.last_error = str(e)
                self.log("poll error (will retry): %s" % e)
                traceback.print_exc()
            # Poll gently before the start, then tighten up once they're racing.
            time.sleep(interval if self.splits else idle_interval)

    # -- dashboard payload -------------------------------------------------
    def snapshot(self):
        with self.lock:
            crossed = {s.get("point"): s for s in self.splits}
            mats = []
            for p in self.points:
                s = crossed.get(p["name"])
                mats.append(
                    {
                        "label": p["label"],
                        "miles": p["miles"],
                        "crossed": bool(s),
                        "at": clean_tod(s.get("timeOfDay")) if s else None,
                        "elapsed": fmt_elapsed(s.get("time")) if s else None,
                        "pace": fmt_pace(s.get("pace") or "") if s else None,
                    }
                )
            last = self.splits[-1] if self.splits else None
            proj_time, proj_clock = parse_projection(last.get("etfp")) if last else (None, None)
            return {
                "runner": (self.runner or {}).get("name"),
                "bib": (self.runner or {}).get("bib"),
                "race": (self.runner or {}).get("race"),
                "status": self.status,
                "dry_run": self.dry_run,
                "recipients": [r.get("label") or r.get("id") for r in self.recipients],
                "scheduled_start": self.start_time,
                "distance": self.distance,
                "mats": mats,
                "projected_finish": proj_clock,
                "projected_time": proj_time,
                "last_poll": self.last_poll.strftime("%H:%M:%S") if self.last_poll else None,
                "last_error": self.last_error,
                "sent": list(reversed(self.state["sent"]))[:20],
                "tracker_url": self.cfg.get("tracker_url"),
            }


# ---------------------------------------------------------------- dashboard

def _page():
    path = os.path.join(HERE, "dashboard.html")
    if os.path.exists(path):
        with open(path) as f:
            return f.read()
    return "<h1>dashboard.html is missing</h1>"


def make_server(bot, port):
    page = _page()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, body, ctype):
            body = body.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path.startswith("/api/state"):
                self._send(json.dumps(bot.snapshot()), "application/json")
            else:
                self._send(page, "text/html; charset=utf-8")

    return HTTPServer(("127.0.0.1", port), Handler)


# --------------------------------------------------------------------- main

def load_config():
    if not os.path.exists(CONFIG_PATH):
        raise SystemExit(
            "No config.json found.\n\n"
            "Run the guided setup:   python3 setup.py\n"
            "Or copy the template:   cp config.example.json config.json"
        )
    with open(CONFIG_PATH) as f:
        return json.load(f)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true", help="send for real, ignoring dry_run")
    ap.add_argument("--preview", action="store_true", help="print sample messages and exit")
    ap.add_argument("--test-send", action="store_true", help="send one test message and exit")
    args = ap.parse_args()

    cfg = load_config()
    # A test send always sends for real — that's the whole point of it.
    bot = RaceBot(cfg, force_live=args.live or args.test_send)
    bot.bootstrap()

    if args.test_send:
        text = (
            "🧪 Test from the race tracker — this is where live race updates will "
            "show up on race day. Nothing to do, ignore this one!"
        )
        ok, results = bot.deliver(text)
        for r in results:
            print(("  ok   " if r["ok"] else "  FAIL ") + r["to"] + ("" if r["ok"] else " — " + r["error"]))
        sys.exit(0 if ok else 1)

    if args.preview:
        import simulate

        simulate.preview(bot)
        return

    port = int(cfg.get("dashboard_port", 8770))
    srv = make_server(bot, port)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    bot.log("dashboard: http://127.0.0.1:%d" % port)

    try:
        bot.run()
    except KeyboardInterrupt:
        bot.log("stopped by user")


if __name__ == "__main__":
    main()
