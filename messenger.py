"""
Delivery of race updates through Messages.app.

Recipients are either group chats (by chat ID) or individual phone
numbers/emails. Run this file directly to list what's available:

    python3 messenger.py --list          # group chats
    python3 messenger.py --list-all      # group chats and 1:1 threads
"""

import argparse
import os
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "send_imessage.applescript")


class SendError(Exception):
    pass


def send(recipient, text, timeout=30):
    """
    Post `text` to one recipient dict: {"kind": "group_chat"|"phone", "id": ...}.
    Raises SendError on failure.
    """
    kind = recipient.get("kind", "group_chat")
    target = recipient.get("id", "")
    if not target:
        raise SendError("recipient has no id")
    try:
        proc = subprocess.run(
            ["osascript", SCRIPT, kind, target, text],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        raise SendError("osascript timed out after %ss" % timeout)
    if proc.returncode != 0:
        raise SendError(_tidy(proc.stderr or proc.stdout or "unknown osascript failure"))
    return True


def _tidy(err):
    """Strip osascript's file:line:col prefix so errors read cleanly."""
    err = (err or "").strip()
    marker = "execution error: "
    if marker in err:
        err = err.split(marker, 1)[1]
    return err.strip()


def _osascript(script, timeout=60):
    proc = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=timeout)
    if proc.returncode != 0:
        raise SendError(_tidy(proc.stderr or "Messages did not respond"))
    return proc.stdout


_LIST_CHATS = """
tell application "Messages"
  set out to ""
  repeat with c in chats
    try
      set cid to id of c
      set nm to ""
      try
        set nm to name of c
      end try
      set out to out & cid & "\t" & nm & linefeed
    end try
  end repeat
  return out
end tell
"""


def list_chats(groups_only=True):
    """[(chat_id, display_name, is_group)] for every chat Messages knows about."""
    rows = []
    for line in _osascript(_LIST_CHATS).splitlines():
        if "\t" not in line:
            continue
        cid, name = line.split("\t", 1)
        cid, name = cid.strip(), name.strip()
        if name == "missing value":
            name = ""
        is_group = ";+;" in cid
        if groups_only and not is_group:
            continue
        rows.append((cid, name, is_group))
    return rows


def check_permission():
    """
    Verify Messages will accept Apple events. Returns (ok, message).
    Worth calling before race day — the macOS consent prompt only appears once,
    and you don't want it appearing while you're out running.
    """
    try:
        _osascript('tell application "Messages" to return (count of chats)', timeout=30)
        return True, "Messages automation is authorised."
    except SendError as e:
        return False, str(e)


def main():
    ap = argparse.ArgumentParser(description="Inspect Messages targets for config.json")
    ap.add_argument("--list", action="store_true", help="list group chats")
    ap.add_argument("--list-all", action="store_true", help="list group chats and 1:1 threads")
    ap.add_argument("--check", action="store_true", help="check Messages automation permission")
    args = ap.parse_args()

    if args.check or not (args.list or args.list_all):
        ok, msg = check_permission()
        print(("OK  " if ok else "NOT AUTHORISED  ") + msg)
        if not ok:
            print(
                "\nGrant it in System Settings > Privacy & Security > Automation,\n"
                "then allow your terminal to control Messages."
            )
        if args.check:
            return

    rows = list_chats(groups_only=not args.list_all)
    if not rows:
        print("No chats found.")
        return
    print("\n%-42s %s" % ("ID (paste into config.json)", "NAME"))
    print("-" * 78)
    for cid, name, is_group in rows:
        kind = "group" if is_group else "1:1"
        print("%-42s %s  [%s]" % (cid, name or "(unnamed)", kind))
    print(
        '\nGroup chat  ->  {"kind": "group_chat", "id": "<ID above>", "label": "..."}'
        '\nOne person  ->  {"kind": "phone", "id": "+15551234567", "label": "..."}'
    )


if __name__ == "__main__":
    main()
