import os
import re
import json
import time
import feedparser
import requests
from google import genai

BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"].strip()
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"].strip()
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"].strip()

client = genai.Client(api_key=GEMINI_API_KEY)
MODEL_ID = "gemini-3.8-flash"

# 요약문이 잘 나오는 언론사를 위로 배치해 속도 최적화
FEEDS = {
    "🇹🇷 터키 뉴스 / Türkiye News (Top 10)": [
        "https://www.dailysabah.com/rssFeed/turkey",
        "https://www.hurriyetdailynews.com/rss",
    ],
    "🌍 중동 정세 / Middle East (Top 10)": [
        "https://www.jpost.com/rss/rssfeedsfrontpage.aspx",
        "https://www.arabnews.com/rss.xml",
    ],
    "💹 경제·국제·비즈니스 / Business & World (Top 10)": [
        "https://moxie.foxnews.com/google-publisher/world.xml",
        "https://www.economymiddleeast.com/feed/",
    ],
}


def get_exchange_rates_text():
    """무료 공개 API로 실시간 USD/TRY, KRW/TRY 환율 조회"""
    try:
        res = requests.get("https://open.er-api.com/v6/latest/USD", timeout=8)
        if not res.ok:
            return ""
        rates = res.json().get("rates", {})
        usd_try = rates.get("TRY")
        usd_krw = rates.get("KRW")
        if usd_try and usd_krw:
            try_krw = usd_krw / usd_try
            return (
                "<b>💱 오늘의 환율 / Exchange Rates</b>\n"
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
    """요약문이 비어 있을 때만 빠르게 메타 태그 추출 (최대 3초 대기)"""
    try:
        headers = {"User-Agent": "Mozilla/5.0"}
        res = requests.get(url, headers=headers, timeout=3)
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


def fetch_candidates(urls, max_candidates=25):
    """선별용 후보 기사 25건 수집"""
    items = []
    seen = set()
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    }

    for url in urls:
        try:
            res = requests.get(url, headers=headers, timeout=8)
            res.raise_for_status()
            feed = feedparser.parse(res.content)
        except Exception as e:
            print(f"[RSS 접속 실패] {url} -> {e}")
            continue

        source_name = feed.feed.get("title", "News").split("-")[0].strip()
        for entry in feed.entries:
            title = entry.get("title", "").strip()
            link = entry.get("link", "").strip()
            if not title or title in seen:
                continue
            seen.add(title)

            raw_summary = clean_html(
                entry.get("summary") or entry.get("description") or ""
            )
            if not raw_summary and link:
                raw_summary = fetch_meta_description(link)

            items.append(
                {
                    "id": len(items),
                    "title": title,
                    "summary": raw_summary[:280],
                    "link": link,
                    "source": source_name,
                }
            )
            if len(items) >= max_candidates:
                return items
    return items


def curate_and_translate_bilingual(candidates, pick_count=10):
    """후보 기사 중 핵심 Top 10을 엄선하고 한국어/영어 버전을 동시에 생성"""
    if not candidates:
        return []

    simplified = [
        {"id": c["id"], "title": c["title"], "summary": c["summary"]}
        for c in candidates
    ]

    prompt = (
        f"아래 뉴스 후보 목록에서 정치·외교·경제·안보적으로 가장 중요하고 화제성이 큰 핵심 기사 {pick_count}개를 엄선해 줘. "
        "사소한 스포츠·가십·중복 기사는 제외해.\n"
        "선정한 각 기사마다 자연스러운 한국어 번역·요약(1~2문장)과 간결한 영어 요약(1~2문장)을 함께 작성해.\n"
        "반드시 아래 키를 가진 순수 JSON 배열로만 응답하고, 설명이나 마크다운 코드블록(```)은 절대 넣지 마:\n"
        '[{"id": 원본id숫자, "ko_title": "한국어 제목", "ko_summary": "한국어 1~2문장 요약", "en_summary": "English 1-2 sentence summary"}]\n\n'
        + json.dumps(simplified, ensure_ascii=False)
    )

    for attempt in range(3):
        try:
            response = client.models.generate_content(
                model=MODEL_ID,
                contents=prompt,
            )
            raw_text = response.text.strip()
            raw_text = re.sub(
                r"^```(?:json)?\s*|\s*```$", "", raw_text, flags=re.DOTALL
            ).strip()
            parsed = json.loads(raw_text)
            if isinstance(parsed, list) and len(parsed) > 0:
                return parsed[:pick_count]
        except Exception as e:
            print(f"[Gemini 선별/번역 에러 ({attempt + 1}/3)] {e}")
            if attempt < 2:
                time.sleep(5)

    # 3회 실패 시 최신순 상위 10건 원문 반환
    return [
        {
            "id": c["id"],
            "ko_title": c["title"],
            "ko_summary": c["summary"],
            "en_summary": c["summary"],
        }
        for c in candidates[:pick_count]
    ]


def send_telegram_message(text):
    url = f"[https://api.telegram.org/bot](https://api.telegram.org/bot){BOT_TOKEN}/sendMessage"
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
    # 1. 실시간 환율 정보 먼저 전송
    rates_text = get_exchange_rates_text()
    if rates_text:
        send_telegram_message(rates_text)
        print("환율 정보 전송 완료!")

    # 2. 섹션별 핵심 Top 10 선별 및 한/영 병기 전송
    for section, urls in FEEDS.items():
        candidates = fetch_candidates(urls, max_candidates=25)
        id_map = {c["id"]: c for c in candidates}
        curated = curate_and_translate_bilingual(candidates, pick_count=10)

        chunk = f"<b>{section}</b>\n\n"
        for i, item in enumerate(curated, 1):
            orig = id_map.get(item.get("id"))
            if not orig:
                continue

            ko_title = escape_html(item.get("ko_title") or orig["title"])
            ko_summary = escape_html(item.get("ko_summary") or "")
            en_title = escape_html(orig["title"])
            en_summary = escape_html(item.get("en_summary") or orig["summary"])
            link = orig["link"]
            source = escape_html(orig["source"])

            entry_text = (
                f'<b>{i}. <a href="{link}">{ko_title}</a></b> <i>({source})</i>\n'
                f"🇰🇷 {ko_summary}\n"
                f"🇺🇸 <i>{en_title}</i>\n"
                f"└ {en_summary}\n\n"
            )

            if len(chunk) + len(entry_text) > 3800:
                send_telegram_message(chunk)
                chunk = entry_text
            else:
                chunk += entry_text

        if chunk.strip():
            send_telegram_message(chunk)
        print(f"{section} 전송 완료!")
        time.sleep(8)


if __name__ == "__main__":
    main()
