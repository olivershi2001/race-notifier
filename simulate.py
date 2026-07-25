#!/usr/bin/env python3
"""
Dry-run the whole pipeline against synthetic splits, so you can read the exact
messages the group chat will get before race morning.

    python3 simulate.py                 # print every message for an 8:00/mi race
    python3 simulate.py --pace 7:30     # try another pace
    python3 simulate.py --replay        # feed them through the real send path
"""

import argparse
import datetime


def _hms(seconds):
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = seconds % 60
    return "%02d:%02d:%05.2f" % (h, m, s)


def _clock(start_dt, seconds):
    t = start_dt + datetime.timedelta(seconds=seconds)
    return t.strftime("%-I:%M:%S %p").lower()


def clock_hm(start_dt, seconds):
    t = start_dt + datetime.timedelta(seconds=seconds)
    return t.strftime("%-I:%M %p").lower()


def _pace_str(sec_per_mile):
    return "%02d:%02d min/mile" % (int(sec_per_mile // 60), int(sec_per_mile % 60))


def build_splits(bot, pace_seconds=480.0, start_clock="6:30:00 am"):
    """Synthesise a plausible set of splits for this runner's actual course."""
    today = datetime.date.today()
    start_dt = datetime.datetime.combine(
        today, datetime.datetime.strptime("6:30:00 AM", "%I:%M:%S %p").time()
    )
    out = []
    prev_mi, prev_secs = 0.0, 0.0
    for p in bot.points:
        mi = p["miles"]
        # The two hill mats run slower; everything else holds steady pace.
        leg_pace = pace_seconds * (1.18 if "HILL" in (p["label"] or "").upper() else 1.0)
        secs = prev_secs + (mi - prev_mi) * leg_pace if mi > 0 else 0.0
        split = {
            "point": p["name"],
            "label": p["label"],
            "time": _hms(secs),
            "timeOfDay": _clock(start_dt, secs),
            "epochTime": "%.2f" % (start_dt.timestamp() + secs),
        }
        if mi > 0:
            leg_mi = max(mi - prev_mi, 0.01)
            split["pace"] = _pace_str((secs - prev_secs) / leg_mi)
            split["paceAvg"] = _pace_str(secs / mi)
        out.append(split)
        prev_mi, prev_secs = mi, secs

    # Backfill the projected finish now that the simulated finish time is known,
    # so the preview stays self-consistent. (Live, this value comes from RTRT.)
    finish_secs = prev_secs
    finish_clock = clock_hm(start_dt, finish_secs)
    for split, p in zip(out, bot.points):
        if p["miles"] > 0 and not p["is_finish"]:
            split["etfp"] = "FINISH~%s~%s" % (_hms(finish_secs).split(".")[0], finish_clock)
    return out


def preview(bot, pace_seconds=480.0):
    splits = build_splits(bot, pace_seconds)
    print()
    print("=" * 62)
    print(" PREVIEW — %d messages, simulated %s race" % (len(splits), _pace_str(pace_seconds)))
    to = [r.get("label") or r.get("id") for r in bot.recipients]
    print(" to: %s" % (", ".join(to) if to else "(no recipients configured yet)"))
    print("=" * 62)
    for s in splits:
        meta = bot.point_meta(s["point"])
        if meta["is_start"] and not bot.cfg.get("send_start_message", True):
            continue
        if meta["is_finish"] and not bot.cfg.get("send_finish_message", True):
            continue
        print("\n--- %s (mile %s) ---" % (meta["label"], meta["miles"]))
        print(bot.compose(s))
    print("\n" + "=" * 62)
    print(" %d total messages would be sent." % len(splits))
    print("=" * 62 + "\n")


def main():
    import race_bot

    ap = argparse.ArgumentParser()
    ap.add_argument("--pace", default="8:00", help="min/mile, e.g. 7:30")
    ap.add_argument("--replay", action="store_true", help="run through the real send path")
    args = ap.parse_args()

    m, s = args.pace.split(":")
    pace_seconds = int(m) * 60 + int(s)

    bot = race_bot.RaceBot(race_bot.load_config())
    bot.bootstrap()

    if args.replay:
        # Keep the simulation entirely in memory — never touch the real state file.
        bot.state = {"announced": [], "sent": []}
        bot._save_state = lambda: None
        for split in build_splits(bot, pace_seconds):
            bot.handle(split)
    else:
        preview(bot, pace_seconds)


if __name__ == "__main__":
    main()
