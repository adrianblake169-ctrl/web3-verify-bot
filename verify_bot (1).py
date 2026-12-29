"""Web3 Verify Bot: Telegram bot that checks a link using Firecrawl.
Usage in Telegram:  /verify <link> <project name>
"""
import json, os, re, time
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from pathlib import Path
from urllib.parse import urlparse

import requests

FC = "https://api.firecrawl.dev/v2"
OFFICIAL_FILE = Path(__file__).with_name("official.json")
# Shared platforms: the domain alone never proves who owns a page.
SHARED = {"x.com", "twitter.com", "t.me", "discord.gg", "discord.com", "github.com", "github.io",
          "docs.google.com", "forms.gle", "medium.com", "vercel.app", "netlify.app", "notion.site"}
SECRET_WORDS = re.compile(r"seed phrase|recovery phrase|private key|secret phrase", re.I)


def host(url):
    h = (urlparse(url).hostname or "").lower()
    return h[4:] if h.startswith("www.") else h


def matches(h, domain):
    return h == domain or h.endswith("." + domain)


def lookalike(h, domain):
    brand = domain.split(".")[0]
    labels = re.split(r"[.\-]", h)
    if len(brand) >= 5 and any(brand in label for label in labels):
        return True
    return SequenceMatcher(None, h, domain).ratio() >= 0.8


def firecrawl(path, body):
    r = requests.post(f"{FC}/{path}", json=body, timeout=25,
                      headers={"Authorization": f"Bearer {os.environ['FIRECRAWL_API_KEY']}"})
    r.raise_for_status()
    return r.json()["data"]


def load_official():
    return json.loads(OFFICIAL_FILE.read_text(encoding="utf-8"))


def verify(url, project):
    h = host(url)
    if urlparse(url).scheme not in ("http", "https") or "." not in h:
        return "❌ Please send a valid link (including https://)."

    domains = load_official().get(project.lower(), [])
    is_official = any(matches(h, d) for d in domains)

    # Run scrape and search at the same time to answer faster.
    with ThreadPoolExecutor(max_workers=2) as pool:
        scrape = pool.submit(firecrawl, "scrape", {"url": url, "formats": ["markdown"], "timeout": 20000})
        search = pool.submit(firecrawl, "search", {"query": f"{project} official website", "limit": 5})
    try:
        page = scrape.result().get("markdown", "")
    except (requests.RequestException, KeyError, ValueError):
        page = None
    try:
        results = search.result().get("web", [])
    except (requests.RequestException, KeyError, ValueError):
        results = []

    mentions_secret = bool(page and SECRET_WORDS.search(page))

    if is_official:
        verdict = "✅ This domain matches the saved official list."
    elif h in SHARED:
        verdict = "❓ Unverified: this is a shared platform, so the domain does not show who owns the page."
    elif any(lookalike(h, d) for d in domains):
        verdict = "🚨 Suspicious: this domain looks like the official one, but it is different."
    else:
        verdict = "❓ Unverified: could not confirm that this is official."

    lines = [verdict, f"Domain: {h}"]
    if page is None:
        lines.append("⚠️ The page could not be read.")
    if mentions_secret:
        lines.append("⚠️ The page mentions a seed phrase or private key. Never share these with anyone.")
    if results:
        lines.append("\nSearch results (not proof, please check them yourself):")
        lines += [f"• {x.get('url')}" for x in results[:5]]
    lines.append("\nNo result guarantees that a link is 100% safe.")
    return "\n".join(lines)


def handle(text):
    parts = text.split(maxsplit=2)
    if len(parts) == 3 and parts[0].split("@")[0] == "/verify":
        return verify(parts[1], parts[2].strip())
    return "Usage: /verify <link> <project name>\nExample: /verify https://firecrawl.dev firecrawl"


def main():
    api = f"https://api.telegram.org/bot{os.environ['TELEGRAM_BOT_TOKEN']}"
    os.environ["FIRECRAWL_API_KEY"]  # fail early if missing
    offset, last_used = 0, {}
    me = requests.get(f"{api}/getMe", timeout=30).json()
    if not me.get("ok"):
        raise SystemExit(f"Telegram rejected the token: {me.get('description')}")
    print(f"Bot is running as @{me['result']['username']}", flush=True)
    while True:
        try:
            data = requests.get(f"{api}/getUpdates", params={"offset": offset, "timeout": 50},
                                timeout=60).json()
            if not data.get("ok"):
                print("Telegram error:", data.get("description"), flush=True)
                time.sleep(5)
                continue
            updates = data["result"]
            for u in updates:
                offset = u["update_id"] + 1
                msg = u.get("message") or {}
                if not msg.get("text", "").startswith("/"):
                    continue
                chat = msg["chat"]["id"]
                print("command received", flush=True)
                parts = msg["text"].split(maxsplit=2)
                paid = len(parts) == 3 and parts[0].split("@")[0] == "/verify"  # only this uses credits
                if paid and time.time() - last_used.get(chat, 0) < 5:
                    reply = "Please wait a few seconds and try again."
                else:
                    if paid:
                        last_used[chat] = time.time()
                    if paid:  # tell the user right away that work has started
                        requests.post(f"{api}/sendMessage", timeout=30,
                                      json={"chat_id": chat, "text": "🔍 Checking..."})
                    reply = handle(msg["text"])
                sent = requests.post(f"{api}/sendMessage", timeout=30,
                                     json={"chat_id": chat, "text": reply,
                                           "disable_web_page_preview": True}).json()
                print("reply sent" if sent.get("ok") else f"send failed: {sent.get('description')}", flush=True)
        except Exception as e:
            # Print the type only: the message may contain the bot token.
            print("error:", type(e).__name__, flush=True)
            time.sleep(5)


if __name__ == "__main__":
    main()
