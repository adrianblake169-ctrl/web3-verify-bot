# Web3 Verify Bot

A Telegram bot that checks airdrop, grant and ambassador links. Built with [Firecrawl](https://firecrawl.dev) `/scrape` and `/search`.

## Setup
1. Install Python 3.9 or newer.
2. Get a bot token from @BotFather on Telegram with `/newbot`.
3. Get an API key from the Firecrawl dashboard.
4. Run:

```bash
pip install -r requirements.txt
export TELEGRAM_BOT_TOKEN="..."
export FIRECRAWL_API_KEY="fc-..."
python verify_bot.py
```
On Windows PowerShell, set variables like this: `$env:TELEGRAM_BOT_TOKEN="..."`

## Usage
```
/verify https://firecrawl.dev firecrawl
```

## Official list
Add a project name (lowercase) and its official domains to `official.json`. Check each domain yourself before adding it.

## Limitations
- Projects that are not on the list are never marked as official.
- A result is not a guarantee of safety.
- Never upload your API key or bot token to GitHub.
