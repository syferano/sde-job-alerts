"""One-time setup: connects your Telegram bot to this repo's GitHub Actions.

Before running it, make a bot: in Telegram, open @BotFather, send /newbot, and pick a
name and a username. BotFather replies with a token like 123456789:AA...

Then, from this folder:  python setup_telegram.py

The script asks for the token (typing stays hidden), checks it with Telegram, waits for
you to press Start in a chat with your bot, sends a test message, and stores the token and
your chat id as the repo's Actions secrets with the GitHub CLI (gh). Neither is printed or
written to disk.
"""
import getpass
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request


def tg(token, method, **params):
    """Call the Bot API. Retries when the connection drops (a flaky network), but not when
    Telegram answers with an error such as a wrong token."""
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/{method}",
                                 data=json.dumps(params).encode(), headers={"Content-Type": "application/json"})
    for attempt in range(6):
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                return json.loads(r.read())["result"]
        except urllib.error.HTTPError:
            raise
        except OSError as e:  # URLError, timeouts, resets
            if attempt == 5:
                raise
            print(f"  Couldn't reach Telegram ({getattr(e, 'reason', e)}); trying again in 5 s...")
            time.sleep(5)


def main():
    repo = sys.argv[1] if len(sys.argv) > 1 else None
    if not repo:
        try:
            repo = subprocess.run(["gh", "repo", "view", "--json", "nameWithOwner", "-q", ".nameWithOwner"],
                                  capture_output=True, text=True, check=True).stdout.strip()
        except (OSError, subprocess.CalledProcessError):
            sys.exit("Couldn't find the GitHub repo. Run this from the repo folder, or pass it: python setup_telegram.py owner/name")
    print(f"Repo: {repo}")

    token = getpass.getpass("Paste the bot token from BotFather (hidden): ").strip()
    try:
        bot = tg(token, "getMe")
    except urllib.error.HTTPError:
        sys.exit("Telegram didn't accept that token. Copy it again from BotFather and rerun.")
    print(f"Token works: this is @{bot['username']}.")

    print(f"\nNow open https://t.me/{bot['username']} in Telegram and press Start (or send it any message).")
    print("Waiting up to 5 minutes...")
    chat, offset = None, None
    deadline = time.time() + 300
    while time.time() < deadline and chat is None:
        params = {"timeout": 20, "allowed_updates": ["message"]}
        if offset is not None:
            params["offset"] = offset
        try:
            updates = tg(token, "getUpdates", **params)
        except urllib.error.HTTPError:
            raise
        except OSError:
            continue  # still offline after the retries: keep waiting until the deadline
        for u in updates:
            offset = u["update_id"] + 1
            msg = u.get("message") or {}
            if msg.get("chat", {}).get("type") == "private":
                chat = msg["chat"]["id"]
    if chat is None:
        sys.exit("No message arrived. Press Start in the bot's chat, then rerun this script.")

    try:
        with open("companies.json", encoding="utf-8") as f:
            what = (json.load(f).get("focus") or {}).get("label") or "fresher SDE roles in India"
    except (OSError, ValueError):
        what = "matching roles"
    tg(token, "sendMessage", chat_id=chat, text=f"✅ Job alerts are connected. New {what} will arrive here.")
    print("Sent a test message to your Telegram.")

    for name, value in (("TELEGRAM_BOT_TOKEN", token), ("TELEGRAM_CHAT_ID", str(chat))):
        r = subprocess.run(["gh", "secret", "set", name, "--repo", repo], input=value, text=True, capture_output=True)
        if r.returncode:
            sys.exit(f"Couldn't save {name} to GitHub: {r.stderr.strip()}")
    print(f"Saved TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID as Actions secrets of {repo}.")

    r = subprocess.run(["gh", "workflow", "run", "watch.yml", "--repo", repo], capture_output=True, text=True)
    print("Started a first run of the watcher." if r.returncode == 0 else
          "Start the first run from the repo's Actions tab (Watch job boards > Run workflow).")


if __name__ == "__main__":
    main()
