import os
import feedparser
import requests

BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]

# 터키, 중동, 경제 RSS 피드 주소 (필요하면 얼마든지 추가/교체 가능)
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
            items.append((title, link, source_name))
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
    res.raise_for_status()

def main():
    # 텔레그램은 한 메시지에 4096자 제한이 있어 섹션별로 나눠서 보냅니다.
    for section, urls in FEEDS.items():
        articles = fetch_headlines(urls, limit=10)
        lines = [f"<b>{section}</b>\n"]
        for i, (title, link, source) in enumerate(articles, 1):
            # HTML 특수문자 충돌 방지
            safe_title = title.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            lines.append(f"{i}. <a href=\"{link}\">{safe_title}</a> <i>({source})</i>")
        message = "\n".join(lines)
        send_telegram_message(message)

if __name__ == "__main__":
    main()
