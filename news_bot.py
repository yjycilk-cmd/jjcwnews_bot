import os
import re
import json
import feedparser
import requests
import time
from google import genai

BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"].strip()
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"].strip()
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"].strip()

client = genai.Client(api_key=GEMINI_API_KEY)
MODEL_ID = "gemini-3.8-flash"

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

def get_exchange_rates_text():
    """무료 공개 API로 실시간 USD/TRY, KRW/TRY 환율 조회"""
    try:
        res = requests.get("https://open.er-api.com/v6/latest/USD", timeout=10)
        if not res.ok:
            return ""
        rates = res.json().get("rates", {})
        usd_try = rates.get("TRY")
        usd_krw = rates.get("KRW")
        if usd_try and usd_krw:
            try_krw = usd_krw / usd_try  # 1리라당 원화
            return (
                "<b>💱 오늘의 환율</b>\n"
                f"• <b>1 USD</b> = {usd_try:,.2f} TRY\n"
                f"• <b>1 TRY</b> = {try_krw:,.2f} KRW (1 USD = {usd_krw:,.0f} KRW)"
            )
    except Exception as e:
        print(f"[환율 조회 에러] {e}")
    return ""

def clean_html(text):
    clean = re.sub(r"<[^>]+>", "", text or "")
    return " ".join(clean.split()).strip()

def fetch_meta_description(url):
    try:
        headers = {"User-Agent": "Mozilla/5.0"}
        res = requests.get(url, headers=headers, timeout=8)
        if not res.ok:
            return ""
        html = res.text
        m = re.search(
            r'<meta[^>]+(?:property=["\']og:description["\']|name=["\']description["\'])[^>]+content=["\']([^"\']+)["\']',
            html,
            re.IGNORECASE,
        )
        if not m:
            m = re.search(
                r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property=["\']og:description["\']|name=["\']description["\'])',
                html,
                re.IGNORECASE,
            )
        if m:
            return clean_html(m.group(1))
    except Exception:
        pass
    return ""

def escape_html(text):
    return (text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

def fetch_headlines(urls, limit=10):
    items = []
    seen = set()
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

    for url in urls:
        try:
            res = requests.get(url, headers=headers, timeout=10)
            res.raise_for_status()
            feed = feedparser.parse(res.content)
        except Exception as e:
            print(f"[RSS 접속 실패] {url} -> {e}")
            continue

        source_name = feed.feed.get("title", "News").split("-")[0].strip()
        print(f"[RSS 수집] {url} -> {len(feed.entries)}건")

        for entry in feed.entries:
            title = entry.get("title", "").strip()
            link = entry.get("link", "").strip()
            if not title or title in seen:
                continue
            seen.add(title)

            raw_summary = clean_html(entry.get("summary") or entry.get("description") or "")
            if not raw_summary and link:
                raw_summary = fetch_meta_description(link)

            items.append({
                "title": title,
                "summary": raw_summary[:300],
                "link": link,
                "source": source_name,
            })
            if len(items) >= limit:
                return items
    return items


def translate_batch_with_gemini(articles):
    if not articles:
        return []

    prompt = (
        "아래 뉴스 기사 목록(title, summary)을 한국어 뉴스 브리핑 스타일로 자연스럽게 번역하고 핵심만 1~2문장으로 간결하게 요약해 줘.\n"
        "반드시 입력과 동일한 순서의 JSON 배열로만 응답하고, 각 객체는 'title'과 'summary' 키만 가져야 해.\n"
        "설명이나 마크다운 코드블록 없이 순수 JSON만 출력해.\n\n"
        + json.dumps(
            [{"title": a["title"], "summary": a["summary"]} for a in articles],
            ensure_ascii=False,
        )
    )

    for attempt in range(3):
        try:
            response = client.models.generate_content(
                model=MODEL_ID,
                contents=prompt,
            )
            raw_text = response.text.strip()
            raw_text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_text, flags=re.DOTALL).strip()
            parsed = json.loads(raw_text)
            if isinstance(parsed, list) and len(parsed) == len(articles):
                return parsed
        except Exception as e:
            print(f"[Gemini 번역 에러 ({attempt + 1}/3)] {e}")
            if attempt < 2:
                time.sleep(5)  # 서버 혼잡 시 5초 대기 후 재시도

    return [{"title": a["title"], "summary": a["summary"]} for a in articles]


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
    # 1. 맨 위에 실시간 환율 정보 먼저 전송
    rates_text = get_exchange_rates_text()
    if rates_text:
        send_telegram_message(rates_text)
        print("환율 정보 전송 완료!")

    # 2. 섹션별 뉴스 전송
    for section, urls in FEEDS.items():
        articles = fetch_headlines(urls, limit=10)
        translated_list = translate_batch_with_gemini(articles)

        chunk = f"<b>{section}</b>\n\n"
        for i, (orig, tr) in enumerate(zip(articles, translated_list), 1):
            safe_title = escape_html(tr.get("title") or orig["title"])
            safe_summary = escape_html(tr.get("summary") or "")
            link = orig["link"]
            source = orig["source"]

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
