"""Web3 Verify Bot: Telegram bot that checks a link using Firecrawl.
Usage in Telegram:  /verify <link> <project name>
"""
import json, os, re, time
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
    r = requests.post(f"{FC}/{path}", json=body, timeout=90,
                      headers={"Authorization": f"Bearer {os.environ['FIRECRAWL_API_KEY']}"})
    r.raise_for_status()
    return r.json()["data"]


def load_official():
    return json.loads(OFFICIAL_FILE.read_text(encoding="utf-8"))


def verify(url, project):
    h = host(url)
    if urlparse(url).scheme not in ("http", "https") or "." not in h:
        return "❌ সঠিক লিংক দিন (https:// সহ)।"

    domains = load_official().get(project.lower(), [])
    is_official = any(matches(h, d) for d in domains)

    try:
        page = firecrawl("scrape", {"url": url, "formats": ["markdown"]}).get("markdown", "")
    except (requests.RequestException, KeyError, ValueError):
        page = None
    try:
        results = firecrawl("search", {"query": f"{project} official website", "limit": 5}).get("web", [])
    except (requests.RequestException, KeyError, ValueError):
        results = []

    mentions_secret = bool(page and SECRET_WORDS.search(page))

    if is_official:
        verdict = "✅ ডোমেইনটি আপনার সেভ করা অফিসিয়াল তালিকার সাথে মেলে।"
    elif h in SHARED:
        verdict = "❓ যাচাই হয়নি: এটা শেয়ার্ড প্ল্যাটফর্ম, ডোমেইন দেখে মালিক বোঝা যায় না।"
    elif any(lookalike(h, d) for d in domains):
        verdict = "🚨 সন্দেহজনক: ডোমেইনটি অফিসিয়াল ডোমেইনের মতো দেখতে, কিন্তু আলাদা।"
    else:
        verdict = "❓ যাচাই হয়নি: অফিসিয়াল কিনা নিশ্চিত করা যায়নি।"

    lines = [verdict, f"ডোমেইন: {h}"]
    if page is None:
        lines.append("⚠️ পেজটি পড়া যায়নি।")
    if mentions_secret:
        lines.append("⚠️ পেজে seed phrase / private key-এর উল্লেখ আছে। এগুলো কখনো কাউকে দেবেন না।")
    if results:
        lines.append("\nসার্চে যা পাওয়া গেছে (এটা প্রমাণ নয়, নিজে যাচাই করুন):")
        lines += [f"• {x.get('url')}" for x in results[:5]]
    lines.append("\nকোনো ফলাফলই ১০০% নিরাপত্তার গ্যারান্টি নয়।")
    return "\n".join(lines)


def handle(text):
    parts = text.split(maxsplit=2)
    if len(parts) == 3 and parts[0].split("@")[0] == "/verify":
        return verify(parts[1], parts[2].strip())
    return "ব্যবহার: /verify <link> <project name>\nউদাহরণ: /verify https://firecrawl.dev firecrawl"


def main():
    api = f"https://api.telegram.org/bot{os.environ['TELEGRAM_BOT_TOKEN']}"
    os.environ["FIRECRAWL_API_KEY"]  # fail early if missing
    offset, last_used = 0, {}
    print("Bot চালু হয়েছে")
    while True:
        try:
            updates = requests.get(f"{api}/getUpdates", params={"offset": offset, "timeout": 50},
                                   timeout=60).json().get("result", [])
            for u in updates:
                offset = u["update_id"] + 1
                msg = u.get("message") or {}
                if not msg.get("text", "").startswith("/"):
                    continue
                chat = msg["chat"]["id"]
                if time.time() - last_used.get(chat, 0) < 20:  # protect credits
                    reply = "একটু অপেক্ষা করে আবার চেষ্টা করুন।"
                else:
                    last_used[chat] = time.time()
                    reply = handle(msg["text"])
                requests.post(f"{api}/sendMessage", timeout=30,
                              json={"chat_id": chat, "text": reply, "disable_web_page_preview": True})
        except Exception as e:
            # Print the type only: the message may contain the bot token.
            print("error:", type(e).__name__)
            time.sleep(5)


if __name__ == "__main__":
    main()
