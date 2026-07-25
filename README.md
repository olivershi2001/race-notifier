# race-notifier

Texts your family every time your runner crosses a timing mat.

Point it at any [RTRT.me](https://rtrt.me) athlete-tracking link — the live
tracker used by a lot of big road races — pick who should hear about it, and it
posts an update to an iMessage group chat (or straight to individual phone
numbers) at every checkpoint, with pace and a projected finish time.

```
📍 Sam just passed 8M (8.0 mi) at 7:34 am.
⏱ 1:04:00 elapsed · 8:00/mi for this stretch · 8:00/mi overall
🎯 On pace to finish around 8:16 am (1:46:18)
➡️ 5.1 miles to go
```

Python 3 standard library only. No accounts, no API keys, no `pip install`,
nothing leaves your machine except the messages themselves.

## Requirements

- **macOS** with Messages.app signed in — sending goes through Messages
- **Python 3.9+** (macOS ships with this)
- A race timed by RTRT.me (your tracking link looks like
  `https://track.rtrt.me/e/EVENT-CODE#/tracker/YOURPID/focus`)

## Quick start

```bash
git clone https://github.com/olivershi2001/race-notifier.git
cd race-notifier
python3 setup.py
```

`setup.py` asks for the tracking link, confirms it found the right runner, lists
your Messages group chats so you can pick one, and lets you add individual phone
numbers. It writes `config.json`, which is gitignored.

Then preview what will actually be sent:

```bash
python3 simulate.py --pace 8:00
```

And send one real test message so you know delivery works:

```bash
python3 race_bot.py --test-send
```

**Do the test send before race day.** The first time it runs, macOS shows a
one-time prompt asking whether your terminal may control Messages. If you skip
this step, that prompt appears when the race starts, with nobody there to click
it, and no messages go out.

On race morning:

```bash
./run.sh --live
```

Leave the window open. It keeps the Mac awake, restarts itself if it crashes,
and exits on its own once the finish is recorded. The dashboard is at
**http://127.0.0.1:8770**.

## An important caveat about "every mile"

Races put timing mats every few miles, not at every mile marker. A half marathon
typically has 6–10; a marathon usually has mats at each 5K. The notifier fires
on **real mat crossings** — it will not invent a position between them, because
bib tracking genuinely has no data there.

Run `python3 simulate.py` and it prints the exact mats on your runner's course,
so you'll know how many messages to expect before race day.

## Configuring by hand

If you'd rather skip the wizard, `cp config.example.json config.json` and edit.
To find chat IDs:

```bash
python3 messenger.py --list
```

```json
{
  "tracker_url": "https://track.rtrt.me/e/EVENT-CODE#/tracker/YOURPID/focus",
  "recipients": [
    { "kind": "group_chat", "id": "iMessage;+;chat123456789", "label": "Family" },
    { "kind": "phone", "id": "+15551234567", "label": "Mom" },
    { "kind": "phone", "id": "grandpa@example.com", "label": "Grandpa" }
  ],
  "dry_run": true,
  "runner_first_name": "Sam"
}
```

| Key | What it does |
|---|---|
| `tracker_url` | Your race's tracking link. Event code and runner ID are read from it. |
| `recipients` | Who gets messages. `group_chat` needs an ID from `messenger.py --list`; `phone` takes any number or email reachable in Messages. |
| `dry_run` | `true` composes without sending. `--live` overrides it. |
| `runner_first_name` | Name used in messages. Defaults to the name on the bib. |
| `poll_seconds` | How often to check while racing (default 20). |
| `idle_poll_seconds` | How often to check before the start (default 60). |
| `send_start_message` | Announce the start. |
| `send_finish_message` | Announce the finish. |
| `include_tracker_link` | Put the tracking link in the start message. |
| `dashboard_port` | Default 8770. |

## Behaviour

- Each mat is announced exactly once. Progress lives in `state.json`, so you can
  stop and restart mid-race without repeating yourself.
- A failed send is **not** marked as delivered — it retries on the next poll.
- Network errors are logged and retried. The loop never dies mid-race.
- Polls slowly before the start, faster once the runner is on course.

## Privacy

Nothing is committed that identifies you. `.gitignore` covers `config.json`
(your tracking link, phone numbers and chat IDs), `.rtrt_token`, `state.json`
and logs. Only `config.example.json` — with placeholder values — is tracked.

The API token isn't a shared secret: RTRT's own web tracker uses a
client-generated ID, so this mints a random one per install into `.rtrt_token`.

## Files

| File | Purpose |
|---|---|
| `setup.py` | Guided setup — writes `config.json` |
| `race_bot.py` | Poller, message composer, dashboard server |
| `rtrt.py` | RTRT.me API client |
| `messenger.py` | Sending, plus `--list` to find chat IDs |
| `send_imessage.applescript` | The actual send |
| `simulate.py` | Preview messages without a live race |
| `dashboard.html` | Web UI |
| `run.sh` | Race-morning launcher |

## Troubleshooting

**"Not authorized to send Apple events"** — System Settings → Privacy &
Security → Automation → allow your terminal to control Messages.

**Nothing is sending** — check the dashboard banner. If it says DRY RUN, restart
with `--live`.

**Wrong recipient** — stop it, fix `config.json`, delete `state.json`, restart.

**"no runner found for tracking ID"** — open your tracking link in a browser and
re-copy it; the ID after `/tracker/` is what matters.

**Sending to one person fails but the group works** — make sure you've messaged
that number from this Mac before, so Messages can resolve it.

## License

MIT
