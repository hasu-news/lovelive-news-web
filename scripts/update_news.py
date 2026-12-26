#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
러브라이브 뉴스 사이트용 실시간 데이터 수집 스크립트 (표준 라이브러리만 사용)

검증된 공개 엔드포인트(2026-12-25 기준 HTTP 200 확인)에서 최신 소식을 모아
`news.json`을 갱신한다. GitHub Actions에서 주기적으로 실행되어 GitHub Pages로 배포된다.

수집 소스
  1. 러브라이브! 시리즈 공식 뉴스 목록 (서버 렌더링 HTML)
     https://www.lovelive-anime.jp/news/            (1페이지)
     https://www.lovelive-anime.jp/news/?page=2     (2페이지)
     + 상위 공식 기사 상세 페이지의 본문 첫 부분(요약 발췌)
  2. Google 뉴스 RSS (일본어) — ラブライブ
     https://news.google.com/rss/search?q=ラブライブ&hl=ja&gl=JP&ceid=JP:ja
  3. 공식 YouTube 채널 RSS (Atom) 3개
     - 러브라이브! 시리즈 공식   channel_id=UCTkyJbRhal4voLZxmdRSssQ
     - 하스노소라 공식           channel_id=UCxUgvwrVfqVpyak4cuKcevQ
     - 이키즈라이부! 공식        channel_id=UCq_7z6POLhgDXWSxUYPYRmg

사용법
  python3 scripts/update_news.py                 # news.json 갱신
  python3 scripts/update_news.py --out news.json --max-google 15 --max-youtube 6
"""

import argparse
import html as html_mod
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parent.parent

KST = timezone(timedelta(hours=9))

UA = (
    "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/125.0.0.0 Mobile Safari/537.36"
)

OFFICIAL_BASE = "https://www.lovelive-anime.jp"
OFFICIAL_NEWS_PAGES = [
    OFFICIAL_BASE + "/news/",
    OFFICIAL_BASE + "/news/?page=2",
]

GOOGLE_NEWS_JP = (
    "https://news.google.com/rss/search?q="
    "%E3%83%A9%E3%83%96%E3%83%A9%E3%82%A4%E3%83%96&hl=ja&gl=JP&ceid=JP:ja"
)

YOUTUBE_FEEDS = [
    {
        "id": "yt_series",
        "label": "Love Live! 시리즈 공식 YouTube",
        "url": "https://www.youtube.com/feeds/videos.xml?channel_id=UCTkyJbRhal4voLZxmdRSssQ",
        "group": None,  # 제목에서 추정, 없으면 etc
    },
    {
        "id": "yt_hasu",
        "label": "하스노소라 공식 YouTube",
        "url": "https://www.youtube.com/feeds/videos.xml?channel_id=UCxUgvwrVfqVpyak4cuKcevQ",
        "group": "hasu",
    },
    {
        "id": "yt_ikizu",
        "label": "이키즈라이부! 공식 YouTube",
        "url": "https://www.youtube.com/feeds/videos.xml?channel_id=UCq_7z6POLhgDXWSxUYPYRmg",
        "group": "etc",
    },
]

# ── 분류 규칙 (index.html의 JS 규칙과 동일하게 유지) ──────────────────────────

SERIES_CLASS_GROUP = {
    "--hasunosora": "hasu",
    "--nijigasaki": "niji",
    "--superstar": "liella",
    "--sunshine": "aqours",
    "--lovelive": "mus",
    "--ikizulive": "etc",
}

SUBCAT_GROUP_MAP = {
    "音楽商品": "music",
    "アニメ映像商品": "anime",
    "キャスト映像商品": "anime",
    "劇場": "anime",
    "アニメ放送/配信": "anime",
    "キャスト配信/ラジオ": "radio",
    "ライブ/イベント": "live",
    "ブック": "music",
    "グッズ": "goods",
    "ゲーム": "goods",
    "メディア": "radio",
    "ご当地情報": "goods",
    "キャンペーン": "goods",
    "その他": "goods",
}

GROUP_KEYWORDS = [
    ("hasu", [
        "蓮ノ空", "ハスノソラ", "はすのそら", "みらくらぱーく", "スリーズブーケ", "dollchestra",
        "日野下花帆", "村野さやか", "夕霧綴理", "乙宗梢", "大沢瑠璃乃", "藤島慈", "百生吟子",
        "徒町小鈴", "安養寺姫芽", "セラス", "桂城泉", "せーはす", "link live dream", "103期", "104期",
        "105期", "106期",
    ]),
    ("niji", [
        "虹ヶ咲", "虹咲", "ニジガサキ", "上原歩夢", "中須かすみ", "桜坂しずく", "朝香果林", "宮下愛",
        "近江彼方", "優木せつ菜", "エマ・ヴェルデ", "天王寺璃奈", "三船栞子", "ミア・テイラー",
        "鐘嵐珠", "ランジュ", "nijigaku", "ニジガク",
    ]),
    ("liella", [
        "スーパースター", "liella", "リエラ", "結ヶ丘", "澁谷かのん", "唐可可", "嵐千砂都",
        "平安名すみれ", "葉月恋", "桜小路きな子", "米女メイ", "若菜四季", "鬼塚夏美",
        "ウィーン・マルガレーテ", "鬼塚冬毬", "リエラジ",
    ]),
    ("aqours", [
        "サンシャイン", "aqours", "アクア", "浦の星", "内浦", "沼津", "高海千歌", "桜内梨子",
        "松浦果南", "黒澤ダイヤ", "渡辺曜", "津島善子", "国木田花丸", "小原鞠莉", "黒澤ルビィ",
        "幻日のヨハネ", "ヨハネ", "saint snow",
    ]),
    ("mus", [
        "μ's", "μ’s", "ミューズ", "音ノ木坂", "高坂穂乃果", "絢瀬絵里", "南ことり", "園田海未",
        "星空凛", "西木野真姫", "東條希", "小泉花陽", "矢澤にこ", "ラブライブ！ダイヤル",
        "snow halation",
    ]),
]

# 카테고리 키워드 검색 전에 지우는 말 — 'ラブライブ' 안의 'ライブ'가 라이브 이벤트로 잡히지 않게.
CAT_STRIP_WORDS = ("ラブライブ", "イキヅライブ", "いきづライブ", "lovelive", "love live")

CAT_KEYWORDS = [
    ("radio", [
        "ラジオ", "生放送", "配信番組", "番組", "ランチタイム", "チャンネル", "みみぺこ",
        "放送局", "パーソナリティ", "公開録音", "音声",
    ]),
    ("anime", [
        "アニメ", "劇場", "映画", "pv", "予告", "放送", "ストーリー", "ova", "上映", "完結編",
        "第1話", "第2話", "テレビ", "vod", "最速", "ティザー", "ドラマ",
    ]),
    ("live", [
        "ライブ", "イベント", "公演", "コンサート", "ツアー", "ファンミ", "追加公演",
        "会場", "ステージ", "フェス", "live event",
    ]),
    ("music", [
        "シングル", "アルバム", "cd", "楽曲", "主題歌", "配信リリース", "ミュージック", "mv",
        "試聴", "サントラ", "音楽", "spot", "オープニング", "エンディング",
        "写真集", "書籍", "雑誌", "ブック",
    ]),
    ("goods", [
        "グッズ", "商品", "コラボ", "pop up", "フィギュア", "ぬいぐるみ", "アクリル", "くじ",
        "カフェ", "メニュー", "バースデー", "誕生日", "キャンペーン", "年賀", "ノベルティ",
        "販売", "受注", "予約", "プレゼント", "缶バッジ", "タペストリー", "キーホルダー",
        "タイアップ", "店舗", "特典", "カード", "ブースター", "アプリ",
    ]),
]


def _lower(s):
    return (s or "").replace("’", "'").lower()


def classify_group_by_keywords(text):
    """제목/본문 키워드로 그룹 추정. 여러 그룹이 동시에 걸리면 etc."""
    hay = _lower(text)
    hits = []
    for group, keys in GROUP_KEYWORDS:
        for k in keys:
            if _lower(k) in hay:
                hits.append(group)
                break
    if len(hits) == 1:
        return hits[0]
    return "etc"


def classify_cat(subcategory, text, default="goods"):
    """공식 하위분류가 있으면 우선 사용하고, 없으면 키워드로 추정 (없으면 default)."""
    if subcategory:
        for jp, cat in SUBCAT_GROUP_MAP.items():
            if jp in subcategory:
                return cat
    hay = _lower(text)
    for w in CAT_STRIP_WORDS:
        hay = hay.replace(w, " ")
    for cat, keys in CAT_KEYWORDS:
        for k in keys:
            if _lower(k) in hay:
                return cat
    return default


# ── HTTP ────────────────────────────────────────────────────────────────────

def http_get(url, timeout=20, retries=1):
    headers = {
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "ja,ko;q=0.9,en;q=0.8",
    }
    last_err = None
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as res:
                raw = res.read(2 * 1024 * 1024)  # 2MB 상한
                charset = res.headers.get_content_charset() or "utf-8"
                return res.status, raw.decode(charset, errors="replace")
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError) as e:
            last_err = e
            if attempt < retries:
                time.sleep(1.0)
    raise RuntimeError("GET 실패 %s: %s" % (url, last_err))


def clean_text(s, limit=None):
    s = html_mod.unescape(s or "")
    s = re.sub(r"<script[\s\S]*?</script>", " ", s, flags=re.I)
    s = re.sub(r"<style[\s\S]*?</style>", " ", s, flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html_mod.unescape(s)
    s = re.sub(r"\s+", " ", s).strip()
    if limit and len(s) > limit:
        cut = s[:limit]
        # 문장 끝이나 공백에서 자르기
        for mark in ("。", "！", "？", "!", "?"):
            pos = cut.rfind(mark)
            if pos >= limit * 0.5:
                return cut[: pos + 1]
        pos = cut.rfind(" ")
        if pos >= limit * 0.5:
            cut = cut[:pos]
        return cut.rstrip(" ,、・") + "…"
    return s


# ── 1. 공식 뉴스 목록 ────────────────────────────────────────────────────────

def parse_official_list(page_html):
    items = []
    blocks = page_html.split('<li class="c-card p-articlelist__item')[1:]
    for block in blocks:
        m_url = re.search(r'href="(https://www\.lovelive-anime\.jp/news/01_\d+\.html)"', block)
        m_date = re.search(r'<time datetime="(\d{4}-\d{2}-\d{2})"', block)
        m_title = re.search(r'<div class="c-card__title">(.*?)</div>', block, re.S)
        if not (m_url and m_date and m_title):
            continue
        url = m_url.group(1)
        num = re.search(r"01_(\d+)\.html", url).group(1)
        title = clean_text(m_title.group(1))

        series = re.findall(r'<li class="c-category c-category__series\s+([^"]+)"[^>]*>\s*(.*?)\s*</li>', block, re.S)
        series_classes = [s[0].strip() for s in series]
        series_labels = [clean_text(s[1]) for s in series]

        m_sub = re.search(r'c-category__subcategory[^>]*>\s*<span>(.*?)</span>', block, re.S)
        subcategory = clean_text(m_sub.group(1)) if m_sub else ""

        m_img = re.search(r'<figure class="c-card__thumb"><img src="([^"]+)"', block)
        img = ""
        if m_img:
            src = html_mod.unescape(m_img.group(1))
            if src.startswith("/"):
                src = OFFICIAL_BASE + src
            if "ogp.png" not in src and src.startswith("https://"):
                img = src

        hashes = [clean_text(h) for h in re.findall(r'href="/news/\?freeword=[^"]*">#([^<]+)</a>', block)]

        # 그룹: 시리즈 태그가 하나면 그 시리즈, 여러 개면 시리즈 통합(etc), 없으면 키워드
        if len(series_classes) == 1:
            group = SERIES_CLASS_GROUP.get(series_classes[0], "etc")
        elif len(series_classes) > 1:
            group = "etc"
        else:
            group = classify_group_by_keywords(title + " " + " ".join(hashes))

        cat = classify_cat(subcategory, title + " " + " ".join(series_labels + hashes), default="goods")

        items.append({
            "id": "off_01_" + num,
            "live": True,
            "group": group,
            "cat": cat,
            "date": m_date.group(1),
            "important": False,
            "title": title,
            "summary": "",
            "source": "러브라이브! 공식 뉴스",
            "sourceId": "official",
            "badge": "공식",
            "url": url,
            "img": img,
            "_subcategory": subcategory,
            "_series": series_labels,
        })
    return items


def fetch_detail_excerpt(url):
    """공식 기사 상세 페이지에서 본문 첫 부분을 발췌."""
    try:
        _, detail = http_get(url)
    except RuntimeError:
        return ""
    m = re.search(r'<div class="p-article__content[^"]*">', detail)
    if not m:
        return ""
    start = m.end()
    end = detail.find('p-article__share', start)
    if end < 0:
        end = detail.find('p-article__related', start)
    if end < 0:
        end = min(len(detail), start + 20000)
    return clean_text(detail[start:end], limit=150)


# ── 2. Google 뉴스 RSS ───────────────────────────────────────────────────────

def parse_google_news(xml_text, max_items=15, max_age_days=14):
    items = []
    root = ET.fromstring(xml_text)
    channel = root.find("channel")
    if channel is None:
        return items
    now = datetime.now(timezone.utc)
    seen_cores = set()
    for it in channel.findall("item"):
        raw_title = (it.findtext("title") or "").strip()
        link = (it.findtext("link") or "").strip()
        pub = (it.findtext("pubDate") or "").strip()
        if not raw_title or not link:
            continue
        # "제목 - 매체" → 제목/매체 분리
        if " - " in raw_title:
            core, source_name = raw_title.rsplit(" - ", 1)
        else:
            core, source_name = raw_title, "Google 뉴스"
        core = clean_text(core)
        source_name = clean_text(source_name)
        core_key = re.sub(r"[\s\u3000・·:：\-–—!！?？「」『』（）()\[\]【】\"'◆◇★☆#＃]", "", _lower(core))
        if core_key in seen_cores:
            continue
        try:
            dt = parsedate_to_datetime(pub)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
        except Exception:
            continue
        if (now - dt) > timedelta(days=max_age_days):
            continue
        seen_cores.add(core_key)
        kst = dt.astimezone(KST)
        group = classify_group_by_keywords(core)
        cat = classify_cat("", core, default="goods")
        items.append({
            "id": "gn_" + core_key[:16],
            "live": True,
            "group": group,
            "cat": cat,
            "date": kst.strftime("%Y-%m-%d"),
            "important": False,
            "title": core,
            "summary": "",  # 반복 기본 요약문(boilerplate)은 만들지 않는다 — 비어 있으면 카드에서 요약 줄을 숨긴다.
            "source": source_name + " · Google 뉴스",
            "sourceId": "gnews",
            "badge": "뉴스",
            "url": link,
            "img": "",
        })
        if len(items) >= max_items:
            break
    return items


# ── 3. YouTube 공식 채널 RSS ─────────────────────────────────────────────────

YT_NS = {
    "a": "http://www.w3.org/2005/Atom",
    "yt": "http://www.youtube.com/xml/schemas/2015",
    "media": "http://search.yahoo.com/mrss/",
}


def parse_youtube(xml_text, feed, max_items=6):
    items = []
    root = ET.fromstring(xml_text)
    for e in root.findall("a:entry", YT_NS):
        title = clean_text(e.findtext("a:title", default="", namespaces=YT_NS))
        vid = e.findtext("yt:videoId", default="", namespaces=YT_NS)
        link_el = None
        for l in e.findall("a:link", YT_NS):
            if l.get("rel") == "alternate":
                link_el = l
                break
        link = link_el.get("href") if link_el is not None else ("https://www.youtube.com/watch?v=" + vid)
        published = e.findtext("a:published", default="", namespaces=YT_NS)
        desc = e.findtext("media:group/media:description", default="", namespaces=YT_NS)
        if not (title and vid and published):
            continue
        try:
            dt = datetime.fromisoformat(published.replace("Z", "+00:00"))
        except Exception:
            dt = datetime.now(timezone.utc)
        kst = dt.astimezone(KST)
        group = feed["group"] if feed["group"] else classify_group_by_keywords(title)
        # YouTube는 제목 기준으로 분류 (본문은 정보가 많아 오탐이 생김). 없으면 '방송(radio)'.
        cat = classify_cat("", title, default="radio")
        first_lines = [ln.strip() for ln in desc.splitlines() if ln.strip() and not ln.strip().startswith("http")]
        snippet = clean_text(" ".join(first_lines[:2]), limit=110)
        items.append({
            "id": "yt_" + vid,
            "live": True,
            "group": group,
            "cat": cat,
            "date": kst.strftime("%Y-%m-%d"),
            "important": False,
            "title": title,
            "summary": snippet,
            "source": feed["label"],
            "sourceId": feed["id"],
            "badge": "YouTube",
            "url": link,
            "img": "https://i.ytimg.com/vi/%s/mqdefault.jpg" % vid,
        })
        if len(items) >= max_items:
            break
    return items


# ── 조립 ────────────────────────────────────────────────────────────────────

def main():
    ap = argparse.ArgumentParser(description="러브라이브 뉴스 news.json 갱신")
    ap.add_argument("--out", default=str(ROOT / "news.json"))
    ap.add_argument("--max-google", type=int, default=15)
    ap.add_argument("--max-youtube", type=int, default=6)
    ap.add_argument("--details", type=int, default=6, help="요약 발췌를 가져올 공식 기사 수")
    ap.add_argument("--max-age-days", type=int, default=14)
    ap.add_argument("--sleep", type=float, default=0.4, help="요청 사이 대기(초)")
    args = ap.parse_args()

    sources = []
    official = []
    gnews = []
    youtube = []
    failures = 0

    # 1) 공식 뉴스 목록 2페이지
    seen_urls = set()
    for idx, page_url in enumerate(OFFICIAL_NEWS_PAGES, start=1):
        sid = "official_%d" % idx
        try:
            status, body = http_get(page_url)
            parsed = [it for it in parse_official_list(body) if it["url"] not in seen_urls]
            for it in parsed:
                seen_urls.add(it["url"])
            official.extend(parsed)
            sources.append({"id": sid, "label": "러브라이브! 공식 뉴스 %d페이지" % idx, "url": page_url,
                            "ok": status == 200, "count": len(parsed)})
        except Exception as e:  # noqa: BLE001
            failures += 1
            sources.append({"id": sid, "label": "러브라이브! 공식 뉴스 %d페이지" % idx, "url": page_url,
                            "ok": False, "count": 0, "note": str(e)[:120]})
        time.sleep(args.sleep)

    # 1-b) 상위 공식 기사 본문 발췌
    if args.details > 0 and official:
        got = 0
        for it in official[: args.details]:
            excerpt = fetch_detail_excerpt(it["url"])
            if excerpt:
                it["summary"] = excerpt
                got += 1
            time.sleep(args.sleep)
        sources.append({"id": "official_detail", "label": "공식 기사 본문 발췌", "url": OFFICIAL_BASE + "/news/",
                        "ok": got > 0, "count": got})
    # 본문 발췌를 못 가져온 공식 기사는 summary를 빈 문자열로 둔다.
    # (예전의 "공식 사이트에 새로 올라온 소식이야…" 같은 반복 기본 요약문은 만들지 않는다.)
    for it in official:
        it.pop("_subcategory", None)
        it.pop("_series", None)

    # 2) Google 뉴스 RSS (일본어)
    try:
        status, body = http_get(GOOGLE_NEWS_JP)
        gnews = parse_google_news(body, max_items=args.max_google, max_age_days=args.max_age_days)
        sources.append({"id": "gnews_jp", "label": "Google 뉴스 (일본어 · ラブライブ)", "url": GOOGLE_NEWS_JP,
                        "ok": status == 200, "count": len(gnews)})
    except Exception as e:  # noqa: BLE001
        failures += 1
        sources.append({"id": "gnews_jp", "label": "Google 뉴스 (일본어 · ラブライブ)", "url": GOOGLE_NEWS_JP,
                        "ok": False, "count": 0, "note": str(e)[:120]})
    time.sleep(args.sleep)

    # 3) YouTube 공식 채널 RSS
    for feed in YOUTUBE_FEEDS:
        try:
            status, body = http_get(feed["url"])
            got = parse_youtube(body, feed, max_items=args.max_youtube)
            youtube.extend(got)
            sources.append({"id": feed["id"], "label": feed["label"], "url": feed["url"],
                            "ok": status == 200, "count": len(got)})
        except Exception as e:  # noqa: BLE001
            failures += 1
            sources.append({"id": feed["id"], "label": feed["label"], "url": feed["url"],
                            "ok": False, "count": 0, "note": str(e)[:120]})
        time.sleep(args.sleep)

    # 합치기 + 중복 제거 (URL, 제목 기준)
    all_items = official + youtube + gnews
    deduped = []
    seen_url = set()
    seen_title = set()
    for it in all_items:
        tkey = re.sub(r"[\s\u3000・·:：\-–—!！?？「」『』（）()\[\]【】\"'◆◇★☆#＃]", "", _lower(it["title"]))
        if it["url"] in seen_url or (tkey and tkey in seen_title):
            continue
        seen_url.add(it["url"])
        if tkey:
            seen_title.add(tkey)
        deduped.append(it)

    deduped.sort(key=lambda x: (x["date"], {"official": 2, "yt_series": 1, "yt_hasu": 1, "yt_ikizu": 1}.get(x["sourceId"], 0)),
                 reverse=True)

    if not deduped:
        print("모든 소스에서 항목을 가져오지 못했습니다. 기존 news.json을 유지합니다.", file=sys.stderr)
        return 1

    data = {
        "version": 2,
        "generatedAt": datetime.now(KST).isoformat(timespec="seconds"),
        "itemCount": len(deduped),
        "sources": sources,
        "items": deduped,
    }

    out_path = Path(args.out)
    tmp_path = out_path.with_suffix(".json.tmp")
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(tmp_path, out_path)

    print("news.json 갱신 완료 → %s" % out_path)
    print("  생성 시각: %s" % data["generatedAt"])
    print("  전체: %d건 (공식 %d · YouTube %d · Google 뉴스 %d)" % (
        len(deduped), len(official), len(youtube), len(gnews)))
    for s in sources:
        mark = "OK " if s["ok"] else "ERR"
        print("  [%s] %-28s %2d건  %s" % (mark, s["label"], s["count"], s.get("note", "")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
