import os
import re
import time
import feedparser
import requests

BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"].strip()
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"].strip()

FEEDS = {
    "🇹🇷 터키 뉴스 (10건)": [
        "https://www.hurriyetdailynews.com/rss",
        "https://www.dailysabah.com/rssFeed/turkey",
    ],
    "🌍 중동 정세 (10건)": [
        "https://www.jpost.com/rss/rssfeedsfrontpage.aspx",
        "https://www.arabnews.com/rss.xml",
    ],
    "💹 경제·국제·비즈니스 (10건)": [
        "https://moxie.foxnews.com/google-publisher/world.xml",
        "https://www.economymiddleeast.com/feed/",
    ],
}

def clean_html(text):
    clean = re.sub(r"<[^>]+>", "", text or "")
    return " ".join(clean.split()).strip()

def translate_ko(text):
    if not text:
        return ""
    short_text = text[:300]

    # 1차 시도: Google Translate GTX API (가장 자연스럽고 빠름)
    try:
        url = "https://translate.googleapis.com/translate_a/single"
        params = {
            "client": "gtx",
            "sl": "auto",
            "tl": "ko",
            "dt": "t",
            "q": short_text,
        }
        headers = {"User-Agent": "Mozilla/5.0"}
        res = requests.get(url, params=params, headers=headers, timeout=10)
        if res.ok:
            data = res.json()
            translated = "".join(part[0] for part in data[0] if part[0])
            if translated:
                return translated
        else:
            print(f"[구글 번역 실패] 상태코드: {res.status_code}")
    except Exception as e:
        print(f"[구글 번역 에러] {e}")

    # 2차 시도: MyMemory 무료 번역 API (구글이 막혔을 때 백업)
    try:
        mm_url = "https://api.mymemory.translated.net/get"
        mm_params = {"q": short_text, "langpair": "en|ko"}
        res = requests.get(mm_url, params=mm_params, timeout=10)
        if res.ok:
            translated = res.json().get("responseData", {}).get("translatedText", "")
            if translated:
                return translated
    except Exception as e:
        print(f"[MyMemory 번역 에러] {e}")

    return short_text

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

            raw_summary = clean_html(entry.get("summary") or entry.get("description") or "")
            ko_title = translate_ko(title)
            ko_summary = translate_ko(raw_summary) if raw_summary else ""
            time.sleep(0.3)  # 차단 방지용 짧은 대기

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
        print(f"텔레그램 에러: {res.status_code} / {res.text}")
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
