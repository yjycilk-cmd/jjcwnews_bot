import os
import feedparser
import requests
from deep_translator import GoogleTranslator

BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"].strip()
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"].strip()
translator = GoogleTranslator(source="auto", target="ko")

FEEDS = {
    "🇹🇷 터키 뉴스 (10건)": [
        "https://www.dailysabah.com/rssFeed/turkey",
        "https://www.hurriyetdailynews.com/rss",
    ],
    "🌍 중동 정세 (10건)": [
        "https://www.aljazeera.com/xml/rss/all.xml",
    ],
    "💹 경제·환율·비즈니스 (10건)": [
        "https://www.dailysabah.com/rssFeed/business",
        "https://www.economymiddleeast.com/feed/",
    ],
}

def translate_ko(text):
    try:
        return translator.translate(text)
    except Exception:
        return text

def fetch_headlines(urls, limit=10):
    items = []
    seen = set()
    for url in urls:
        feed = feedparser.parse(url)
        source_name = feed.feed.get("title", "News").split("-")[0].strip()
        for entry in feed.entries:
            title = entry.get("title", "").strip()
            link = entry.get("link", "").strip()
            if not title or title in seen:
                continue
            seen.add(title)
            ko_title = translate_ko(title)
            items.append((ko_title, link, source_name))
            if len(items) >= limit:
                return items
    return items

def send_telegram_message(text):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": CHAT_ID,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    res = requests.post(url, json=payload, timeout=15)
    if not res.ok:
        print(f"텔레그램 에러 상세 응답: {res.status_code} / {res.text}")
        res.raise_for_status()

def main():
    for section, urls in FEEDS.items():
        articles = fetch_headlines(urls, limit=10)
        lines = [f"<b>{section}</b>\n"]
        if not articles:
            lines.append("가져온 기사가 없습니다.")
        else:
            for i, (title, link, source) in enumerate(articles, 1):
                safe_title = title.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                lines.append(f"{i}. <a href=\"{link}\">{safe_title}</a> <i>({source})</i>")
        message = "\n".join(lines)
        send_telegram_message(message)
        print(f"{section} 전송 완료!")

if __name__ == "__main__":
    main()
