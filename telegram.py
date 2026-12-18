"""Sends alerts through a Telegram bot. Token and chat id come from the environment."""
import json
import os
import time
import urllib.error
import urllib.request

LIMIT = 4000  # Telegram's cap is 4096 characters a message


def configured():
    return bool(os.environ.get("TELEGRAM_BOT_TOKEN") and os.environ.get("TELEGRAM_CHAT_ID"))


def send(text, silent=False):
    """Send one HTML message. Raises if Telegram refuses it."""
    token, chat = os.environ["TELEGRAM_BOT_TOKEN"], os.environ["TELEGRAM_CHAT_ID"]
    body = json.dumps({"chat_id": chat, "text": text[:LIMIT], "parse_mode": "HTML",
                       "disable_web_page_preview": True, "disable_notification": silent}).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=body,
                                 headers={"Content-Type": "application/json"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < 2:  # too many messages: wait as told
                try:
                    wait = json.loads(e.read()).get("parameters", {}).get("retry_after", 3)
                except Exception:
                    wait = 3
                time.sleep(min(int(wait) + 1, 30))
                continue
            raise
        time.sleep(1)


def chunks(lines, sep="\n\n"):
    """Join lines into messages that fit Telegram's size limit."""
    out, cur = [], ""
    for line in lines:
        if cur and len(cur) + len(sep) + len(line) > LIMIT:
            out.append(cur)
            cur = line
        else:
            cur = f"{cur}{sep}{line}" if cur else line
    if cur:
        out.append(cur)
    return out
