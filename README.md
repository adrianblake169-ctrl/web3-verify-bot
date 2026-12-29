# Web3 Verify Bot

Telegram bot that checks airdrop, grant and ambassador links. Built with [Firecrawl](https://firecrawl.dev) `/scrape` and `/search`.

## চালানোর নিয়ম
1. Python 3.9+ ইনস্টল করুন।
2. Telegram-এ @BotFather থেকে `/newbot` দিয়ে token নিন।
3. Firecrawl dashboard থেকে API key নিন।
4. চালান:

```bash
pip install -r requirements.txt
export TELEGRAM_BOT_TOKEN="..."
export FIRECRAWL_API_KEY="fc-..."
python verify_bot.py
```
Windows PowerShell-এ: `$env:TELEGRAM_BOT_TOKEN="..."` এভাবে সেট করুন।

5. বটে লিখুন: `/verify https://firecrawl.dev firecrawl`

## অফিসিয়াল তালিকা
`official.json`-এ প্রজেক্টের নাম (ছোট হাতের) আর অফিসিয়াল ডোমেইন যোগ করুন। যোগ করার আগে নিজে যাচাই করুন।

## সীমাবদ্ধতা
- তালিকায় না থাকা প্রজেক্টকে বট "যাচাই হয়নি" বলবে।
- ফলাফল নিরাপত্তার গ্যারান্টি নয়।
- API key বা token কখনো GitHub-এ আপলোড করবেন না।
