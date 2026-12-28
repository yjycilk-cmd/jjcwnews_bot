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
