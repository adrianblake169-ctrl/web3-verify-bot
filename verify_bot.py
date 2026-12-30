"""Web3 Verify Bot: Telegram bot that checks a link using Firecrawl.
Usage in Telegram:  send a link (optionally followed by the project name)
"""
import html, json, os, re, time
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
    # Short brands (4 letters) must be a whole word; longer ones may be part of a word.
    if (len(brand) >= 4 and brand in labels) or (len(brand) >= 5 and any(brand in x for x in labels)):
        return True
    return SequenceMatcher(None, h, domain).ratio() >= 0.8


def firecrawl(path, body):
    r = requests.post(f"{FC}/{path}", json=body, timeout=50,
                      headers={"Authorization": f"Bearer {os.environ['FIRECRAWL_API_KEY']}"})
    r.raise_for_status()
    return r.json()["data"]


def load_official():
    return json.loads(OFFICIAL_FILE.read_text(encoding="utf-8"))


CG = "https://api.coingecko.com/api/v3"
CG_CACHE = {}  # project -> (time, coin name, domains)


def coingecko(path, params=None):
    key = os.environ.get("COINGECKO_API_KEY")  # optional free Demo key
    headers = {"x-cg-demo-api-key": key} if key else {}
    r = requests.get(f"{CG}/{path}", params=params, headers=headers, timeout=10)
    r.raise_for_status()
    return r.json()


def coingecko_domains(project):
    """Return (coin name, website domains) listed on CoinGecko for an exact project name."""
    name = project.strip().lower()
    saved = CG_CACHE.get(name)
    if saved and time.time() - saved[0] < 3600:
        return saved[1], saved[2]
    # Exact name or id only, and ranked coins only: copycat tokens reuse names and symbols.
    found = [c for c in coingecko("search", {"query": name})["coins"]
             if name in (c["name"].lower(), c["id"]) and c.get("market_cap_rank")]
    title, domains = None, []
    if found:
        coin = min(found, key=lambda c: c["market_cap_rank"])
        data = coingecko(f"coins/{coin['id']}", {"localization": "false", "tickers": "false",
                         "market_data": "false", "community_data": "false", "developer_data": "false"})
        title = coin["name"]
        domains = [host(u) for u in data["links"]["homepage"] if u]
        domains = [d for d in domains if d and d not in SHARED]
    CG_CACHE[name] = (time.time(), title, domains)
    return title, domains


def quick_verdict(url, project):
    """Domain check against the saved list first, then the website listed on CoinGecko."""
    h = host(url)
    if urlparse(url).scheme not in ("http", "https") or "." not in h:
        return "❌ Please send a valid link (including https://)."
    domains = load_official().get(project.lower(), [])
    source = "the saved official list"
    if not domains:
        try:
            title, domains = coingecko_domains(project)
        except (requests.RequestException, KeyError, ValueError):
            return f"❓ Unverified: the CoinGecko lookup is not available right now. Try again later.\nDomain: {h}"
        source = f"the website CoinGecko lists for {title}"
    if not domains:
        verdict = f"❓ Unverified: no official website found for '{project}'. Send the link again with the full project name after it."
    elif any(matches(h, d) for d in domains):
        verdict = f"✅ This domain matches {source}."
    elif h in SHARED:
        verdict = "❓ Unverified: this is a shared platform, so the domain does not show who owns the page."
    elif any(lookalike(h, d) for d in domains):
        verdict = f"🚨 Suspicious: this domain looks like {source}, but it is different."
    else:
        verdict = f"❓ Unverified: this domain is not in {source}."
    compared = f"\nCompared with: {', '.join(domains)}" if domains else ""
    return f"{verdict}\nDomain: {h}{compared}"


DETAILS = {"type": "object", "properties": {
    "summary": {"type": "string"}, "reward": {"type": "string"},
    "deadline": {"type": "string"}, "requirements": {"type": "string"}}}
LABELS = [("summary", "About"), ("reward", "Reward"), ("deadline", "Deadline"), ("requirements", "Requirements")]


def research(url, project):
    """Slower part: read the page and search the web at the same time."""
    formats = ["markdown", {"type": "json", "schema": DETAILS,
                            "prompt": "Only facts written on this page. Leave a field empty if not stated."}]
    with ThreadPoolExecutor(max_workers=2) as pool:
        scrape = pool.submit(firecrawl, "scrape", {"url": url, "formats": formats, "waitFor": 3000, "timeout": 40000})
        search = pool.submit(firecrawl, "search", {"query": f'"{host(url)}"', "limit": 5})
    try:
        data = scrape.result()
        page, details = data.get("markdown", ""), data.get("json") or {}
    except (requests.RequestException, KeyError, ValueError):
        page, details = None, {}
    try:
        results = search.result().get("web", [])
    except (requests.RequestException, KeyError, ValueError):
        results = []

    lines = []
    if page is None:
        lines.append("⚠️ The page could not be read.")
    else:
        found = [(label, str(details[key])[:300]) for key, label in LABELS if details.get(key)]
        lines.append("📄 <b>What the page says</b> <i>(claims, not verified)</i>")
        lines += [f"• <b>{label}:</b> {esc(value)}" for label, value in found]
        if not found:
            lines.append("• No clear details found on this page.")
        if len(page) < 300:
            lines.append("⚠️ Very little text could be read, so details may be missing.")
        if SECRET_WORDS.search(page):
            lines.append("\n🔐 <b>This page mentions a seed phrase or private key. Never share these.</b>")
    lines.append("\n🌐 <b>Search results for this domain</b> <i>(not proof)</i>")
    links = [str(x.get("url", "")) for x in results[:3]]
    lines += [f"• {esc(u[:200])}" for u in links] or ["• Nothing found."]
    return "\n".join(lines), page is not None


def esc(value):
    return html.escape(str(value), quote=False)


def card(verdict_text, body):
    """Build the final message. verdict_text comes from quick_verdict()."""
    first, *rest = verdict_text.split("\n")
    icon, _, reason = first.partition(" ")
    title = {"✅": "MATCH", "🚨": "SUSPICIOUS", "❓": "UNVERIFIED"}.get(icon, "RESULT")
    reason = reason.split(": ", 1)[1] if reason.startswith(("Unverified:", "Suspicious:")) else reason
    info = "\n".join(esc(line) for line in rest)
    return (f"{icon} <b>{title}</b>\n{esc(reason[:1].upper() + reason[1:])}\n\n{info}\n"
            f"━━━━━━━━━━━━━━\n{body}\n━━━━━━━━━━━━━━\n"
            "<i>No check can guarantee that a link is 100% safe.</i>")


WELCOME = ("🛡️ <b>Web3 Verify Bot</b>\n"
           "Check a Web3 link before you connect your wallet.\n\n"
           "<b>How to use</b>\nSend a link and the project name:\n<code>aave.com aave</code>\n\n"
           "✅ matches the official website\n🚨 looks like a fake copy\n❓ cannot confirm, be careful\n\n"
           "Tap a button below to try it.\n<i>Powered by Firecrawl</i>")
KEYBOARD = {"keyboard": [["firecrawl.dev firecrawl", "aave.com aave"],
                         ["firecrawl-airdrop.example firecrawl", "/help"]], "resize_keyboard": True}


def telegram(api, method, **body):
    data = requests.post(f"{api}/{method}", json=body, timeout=30).json()
    if not data.get("ok"):
        print(f"{method} failed: {data.get('description')}", flush=True)
    return data


def send(api, chat, text, markup=None):
    extra = {"reply_markup": markup} if markup else {}
    return telegram(api, "sendMessage", chat_id=chat, text=text, parse_mode="HTML",
                    disable_web_page_preview=True, **extra)


def guess_project(url):
    """Guess the project from the domain. A guess can never create a match by itself."""
    h = host(url)
    words = [w for w in re.split(r"[.\-]", h)[:-1] if len(w) >= 4]
    official = load_official()
    for word in words:
        if word in official:
            return word
    for word in words:
        try:
            if coingecko_domains(word)[1]:
                return word
        except (requests.RequestException, KeyError, ValueError):
            break
    return words[-1] if words else h


def parse(text):
    """Accept 'link', 'link name', or the same after /verify. Return (url, project or None)."""
    parts = text.split()
    if parts and parts[0].split("@")[0].lower() in ("/verify", "verify"):
        parts = parts[1:]
    if not parts or parts[0].startswith("/") or "." not in parts[0].strip("."):
        return None
    url = parts[0] if "://" in parts[0] else "https://" + parts[0]
    return url, " ".join(parts[1:]) or None


RUNNING = set()   # (chat, url, project) being checked now
REPORTS = {}      # (url, project) -> (time, report): repeats cost no credits
RECENT = {}       # chat -> times of paid checks in the last hour
HOURLY_LIMIT = 20


def report(chat, request):
    saved = REPORTS.get(request)
    if saved and time.time() - saved[0] < 600:
        return saved[1]
    used = [t for t in RECENT.get(chat, []) if time.time() - t < 3600]
    if len(used) >= HOURLY_LIMIT:
        return "⏱️ Hourly research limit reached. Please try again later."
    RECENT[chat] = used + [time.time()]
    body, complete = research(*request)
    if complete:
        REPORTS[request] = (time.time(), body)
    return body


def answer(api, chat, text):
    try:
        request = parse(text)
        if not request:
            send(api, chat, WELCOME, KEYBOARD)
            return
        url, project = request
        request = (url, project or guess_project(url))
        verdict = quick_verdict(*request)
        if verdict.startswith("❌"):
            send(api, chat, esc(verdict))
            return
        # Show the verdict at once, then update the same message with the research.
        first = send(api, chat, card(verdict, "⏳ Reading the page and searching..."))
        started = time.time()
        final = card(verdict, report(chat, request))
        message_id = first.get("result", {}).get("message_id")
        edited = message_id and telegram(api, "editMessageText", chat_id=chat, message_id=message_id,
                                         text=final, parse_mode="HTML", disable_web_page_preview=True)
        if not (edited and edited.get("ok")):
            send(api, chat, final)
        print(f"reply sent, research took {time.time() - started:.1f}s", flush=True)
    except Exception as e:
        # Print the type only: the message may contain the bot token.
        print("error:", type(e).__name__, flush=True)


def main():
    api = f"https://api.telegram.org/bot{os.environ['TELEGRAM_BOT_TOKEN']}"
    os.environ["FIRECRAWL_API_KEY"]  # fail early if missing
    offset = 0
    workers = ThreadPoolExecutor(max_workers=4)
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
                if not msg.get("text"):
                    continue
                chat = msg["chat"]["id"]
                print("command received", flush=True)
                job = (chat, parse(msg["text"]))
                if job in RUNNING:  # same check already in progress: ignore the repeat
                    continue
                RUNNING.add(job)
                future = workers.submit(answer, api, chat, msg["text"])
                future.add_done_callback(lambda _, job=job: RUNNING.discard(job))
        except Exception as e:
            # Print the type only: the message may contain the bot token.
            print("error:", type(e).__name__, flush=True)
            time.sleep(5)


if __name__ == "__main__":
    main()
