import os
import re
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

def clean_html(text):
    # RSS 요약문에 섞여 있는 HTML 태그 제거
    clean = re.sub(r"<[^>]+>", "", text or "")
    return " ".join(clean.split()).strip()

def translate_ko(text):
    if not text:
        return ""
    try:
        # 너무 긴 요약은 250자 정도로 잘라서 번역 속도 최적화
        short_text = text[:250]
        return translator.translate(short_text)
    except Exception:
        return text[:200]

def escape_html(text):
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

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
            
            # 제목 + 요약(description/summary) 둘 다 한국어로 번역
            raw_summary = clean_html(entry.get("summary") or entry.get("description") or "")
            ko_title = translate_ko(title)
            ko_summary = translate_ko(raw_summary) if raw_summary else ""
            
            items.append((ko_title, ko_summary, link, source_name))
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
        chunk = f"<b>{section}</b>\n\n"
        
        for i, (title, summary, link, source) in enumerate(articles, 1):
            safe_title = escape_html(title)
            safe_summary = escape_html(summary)
            
            entry_text = f"<b>{i}. <a href=\"{link}\">{safe_title}</a></b> <i>({source})</i>\n"
            if safe_summary:
                entry_text += f"└ {safe_summary}\n\n"
            else:
                entry_text += "\n"
            
            # 텔레그램 1메시지 제한(4096자) 넘지 않도록 자동 분할 전송
            if len(chunk) + len(entry_text) > 3800:
                send_telegram_message(chunk)
                chunk = entry_text
            else:
                chunk += entry_text
        
        if chunk.strip():
            send_telegram_message(chunk)
        print(f"{section} 전송 완료!")

if __name__ == "__main__":
    main()
