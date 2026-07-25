#!/usr/bin/env python3
"""
Guided setup. Asks for your tracking link and who should get the updates,
then writes config.json (which is gitignored).

    python3 setup.py
"""

import json
import os
import sys

import rtrt

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(HERE, "config.json")
EXAMPLE_PATH = os.path.join(HERE, "config.example.json")


def ask(prompt, default=None):
    suffix = " [%s]: " % default if default else ": "
    try:
        val = input(prompt + suffix).strip()
    except (EOFError, KeyboardInterrupt):
        print("\nCancelled.")
        sys.exit(1)
    return val or (default or "")


def yes(prompt, default=True):
    d = "Y/n" if default else "y/N"
    val = ask("%s (%s)" % (prompt, d)).lower()
    if not val:
        return default
    return val.startswith("y")


def load_template():
    with open(EXAMPLE_PATH) as f:
        cfg = json.load(f)
    return {k: v for k, v in cfg.items() if not k.startswith("_comment")}


def pick_recipients():
    """Let the user choose group chats from a list and/or type phone numbers."""
    import messenger

    recipients = []

    print("\nReading your Messages chats…")
    try:
        chats = messenger.list_chats(groups_only=True)
    except messenger.SendError as e:
        print("  Couldn't read them: %s" % e)
        print("  You can still add phone numbers by hand, or grant access in")
        print("  System Settings > Privacy & Security > Automation and re-run.")
        chats = []

    if chats:
        print("\nGroup chats found:\n")
        for i, (cid, name, _) in enumerate(chats, 1):
            print("  %2d. %s" % (i, name or "(unnamed group)"))
        print("\nPick the group chats that should get race updates.")
        raw = ask("Enter numbers separated by commas (or blank to skip)")
        for bit in [b.strip() for b in raw.split(",") if b.strip()]:
            if not bit.isdigit() or not (1 <= int(bit) <= len(chats)):
                print("  skipping '%s' — not one of the listed numbers" % bit)
                continue
            cid, name, _ = chats[int(bit) - 1]
            label = name or ask("  Label for this chat", "Group chat")
            recipients.append({"kind": "group_chat", "id": cid, "label": label})
            print("  added: %s" % label)

    print("\nAdd individual phone numbers or emails (anyone reachable in Messages).")
    print("Press Enter on a blank line when you're done.")
    while True:
        num = ask("  Phone number or email")
        if not num:
            break
        label = ask("    Who is this?", num)
        recipients.append({"kind": "phone", "id": num, "label": label})
        print("    added: %s" % label)

    return recipients


def main():
    print("=" * 64)
    print(" race-notifier setup")
    print("=" * 64)

    if os.path.exists(CONFIG_PATH):
        if not yes("\nconfig.json already exists. Overwrite it?", default=False):
            print("Leaving it alone.")
            return

    cfg = load_template()

    # -- the race ---------------------------------------------------------
    print("\nOpen your race's athlete tracking page and copy the URL.")
    print("It looks like: https://track.rtrt.me/e/EVENT-CODE#/tracker/YOURPID/focus")
    runner = None
    while True:
        url = ask("\nTracking URL")
        event, pid = rtrt.parse_tracker_url(url)
        if not event or not pid:
            print("  Couldn't find the event code and tracking ID in that URL. Try again.")
            continue
        print("  Looking up %s / %s …" % (event, pid))
        try:
            api = rtrt.RTRT(event, cfg.get("appid"))
            runner = api.profile(pid)
        except Exception as e:
            print("  Lookup failed: %s" % e)
            if yes("  Use this URL anyway?", default=False):
                cfg["tracker_url"] = url
                break
            continue
        print(
            "\n  Found: %s — bib %s — %s"
            % (runner.get("name"), runner.get("bib"), runner.get("race"))
        )
        if yes("  Is that the right runner?"):
            cfg["tracker_url"] = url
            break

    cfg["runner_first_name"] = ask(
        "\nFirst name to use in messages", (runner or {}).get("fname") or ""
    )

    # -- who gets the texts ------------------------------------------------
    cfg["recipients"] = pick_recipients()
    if not cfg["recipients"]:
        print("\nNo recipients chosen — you can add them to config.json later.")

    # -- write -------------------------------------------------------------
    with open(CONFIG_PATH, "w") as f:
        json.dump(cfg, f, indent=2)
        f.write("\n")

    print("\n" + "=" * 64)
    print(" Wrote config.json  (gitignored — your details stay local)")
    print("=" * 64)
    print(
        "\nNext:\n"
        "  1. python3 simulate.py            preview the messages\n"
        "  2. python3 race_bot.py --test-send   send one real test\n"
        "  3. ./run.sh --live                on race day\n"
        "\nIt stays in dry-run mode until you pass --live."
    )


if __name__ == "__main__":
    main()
