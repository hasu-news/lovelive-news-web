#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
러브라이브 뉴스 → 디스코드(#사이트-소식) 새 소식 자동 알림 (표준 라이브러리만 사용)

GitHub Actions 워크플로(.github/workflows/deploy.yml)에서 update_news.py 다음에 실행된다.
직전에 배포된 live news.json과 새로 수집한 news.json을 id/url로 비교해 '새 항목'만
디스코드 웹훅으로 보낸다 (한 번에 최대 5건, 최신순, 0.6초 간격).

  * DISCORD_WEBHOOK_URL 환경변수가 없으면 아무것도 하지 않고 정상 종료(0)
  * 웹훅 URL(토큰)은 절대 화면·로그에 출력하지 않는다
  * 이전 목록을 가져오지 못하면 첫 실행(부트스트랩)으로 보고 알림을 건너뛴다
    (오래된 소식 40여 건이 한꺼번에 올라가지 않게)

사용법
  python3 scripts/post_discord.py --new _site/news.json \
      --old-url https://hasu-news.github.io/lovelive-news-web/news.json \
      --old-file _src/lovelive-news-site/news.json
  python3 scripts/post_discord.py --test     # 연동 확인용 테스트 메시지 1건 전송
  python3 scripts/post_discord.py --dry-run  # 실제 전송 없이 비교 결과만 출력
"""

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

SITE_URL = "https://hasu-news.github.io/lovelive-news-web/"
DEFAULT_OLD_URL = SITE_URL + "news.json"
DEFAULT_NEW = "_site/news.json"
MAX_LIMIT = 5

UA = "LoveLiveNewsBot/1.0 (+" + SITE_URL + ")"

# index.html의 그룹 대표색(--g-*)과 맞춘 색상 + 점 이모지
GROUP_META = {
    "hasu": {"label": "하스노소라", "dot": "🌸", "color": 0x3182F6},
    "niji": {"label": "니지가사키", "dot": "🌈", "color": 0xEB4C6E},
    "liella": {"label": "Liella!", "dot": "⭐", "color": 0xF29A1F},
    "aqours": {"label": "Aqours", "dot": "🌊", "color": 0x17A9C6},
    "mus": {"label": "μ's", "dot": "🎵", "color": 0x8B5CF6},
    "etc": {"label": "기타·공식", "dot": "📰", "color": 0x8B95A1},
}

SOURCE_PRIO = {"official": 3, "yt_series": 2, "yt_hasu": 2, "yt_ikizu": 2}


def log(msg):
    print("[discord] " + msg, flush=True)


def redact(text, webhook_url=""):
    """로그·오류 메시지에 웹훅 URL/토큰이 절대 남지 않게 가린다."""
    if not text:
        return text
    out = str(text)
    if webhook_url:
        out = out.replace(webhook_url, "***")
        parts = [p for p in webhook_url.rstrip("/").split("/") if p]
        if len(parts) >= 2:
            for secret in (parts[-1], parts[-2]):
                if len(secret) >= 6:
                    out = out.replace(secret, "***")
    return out


def describe_error(exc):
    if isinstance(exc, urllib.error.HTTPError):
        return "HTTP %s" % exc.code
    if isinstance(exc, urllib.error.URLError):
        return "URLError: %s" % str(exc.reason)[:140]
    return "%s: %s" % (type(exc).__name__, str(exc)[:140])


def truncate(s, limit):
    s = re.sub(r"\s+", " ", s or "").strip()
    if len(s) <= limit:
        return s
    return s[: limit - 1].rstrip(" ,、・") + "…"


def canon_url(u):
    return (u or "").strip().split("#")[0].rstrip("/")


def load_items(path):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict):
        items = data.get("items") or []
    elif isinstance(data, list):
        items = data
    else:
        items = []
    return [it for it in items if isinstance(it, dict)]


def fetch_old_items(url, timeout=20, retries=2):
    """직전 배포된 live news.json을 가져온다. 실패하면 None."""
    sep = "&" if "?" in url else "?"
    target = "%s%st=%d" % (url, sep, int(time.time()))
    headers = {
        "User-Agent": UA,
        "Accept": "application/json,*/*;q=0.8",
        "Cache-Control": "no-cache",
        "Pragma": "no-cache",
    }
    last = ""
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(target, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as res:
                raw = res.read().decode("utf-8", errors="replace")
            data = json.loads(raw)
            items = data.get("items") if isinstance(data, dict) else data
            if isinstance(items, list):
                return [it for it in items if isinstance(it, dict)]
            last = "응답에 items 목록이 없음"
        except Exception as e:  # noqa: BLE001
            last = describe_error(e)
        if attempt < retries:
            time.sleep(1.5)
    log("직전 live news.json을 가져오지 못했어요 (%s)" % (last or "알 수 없음"))
    return None


def post_json(webhook_url, payload, timeout=15, retries=2):
    """웹훅으로 JSON 1건 POST. (성공여부, 안전한 메모) 반환."""
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json", "User-Agent": UA}
    last = "재시도 실패"
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(webhook_url, data=body, headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=timeout) as res:
                res.read()
                if res.status in (200, 204):
                    return True, "HTTP %s" % res.status
                last = "HTTP %s" % res.status
        except urllib.error.HTTPError as e:
            detail = ""
            try:
                detail = e.read().decode("utf-8", errors="replace")[:200]
            except Exception:  # noqa: BLE001
                pass
            detail = redact(detail, webhook_url)
            if e.code == 429:
                wait = 1.5
                m = re.search(r'"retry_after"\s*:\s*([0-9.]+)', detail or "")
                if m:
                    wait = min(10.0, float(m.group(1)) + 0.2)
                time.sleep(wait)
                last = "HTTP 429 (rate limited)"
                continue
            last = "HTTP %s %s" % (e.code, detail.strip())
            if e.code >= 500 and attempt < retries:
                time.sleep(1.5 * (attempt + 1))
                continue
            return False, last
        except Exception as e:  # noqa: BLE001
            last = describe_error(e)
            if attempt < retries:
                time.sleep(1.5 * (attempt + 1))
                continue
            return False, redact(last, webhook_url)
    return False, redact(last, webhook_url)


def build_item_embed(it):
    g = GROUP_META.get(it.get("group") or "etc", GROUP_META["etc"])
    badge = (it.get("badge") or "").strip()
    author_name = "%s %s%s" % (g["dot"], g["label"], (" · " + badge) if badge else "")
    title = truncate(it.get("title"), 250) or "(제목 없음)"
    url = (it.get("url") or SITE_URL).strip()
    summary = truncate(it.get("summary"), 280)
    embed = {
        "author": {"name": author_name[:256]},
        "title": title,
        "url": url,
        "color": g["color"],
        "fields": [
            {"name": "출처", "value": truncate(it.get("source") or "러브라이브 뉴스", 120), "inline": True},
            {"name": "날짜", "value": (it.get("date") or "-")[:20], "inline": True},
        ],
        "footer": {"text": "러브라이브 뉴스 · Oshitsuu 사이트 소식"},
    }
    if summary:
        embed["description"] = summary
    img = (it.get("img") or "").strip()
    if img.startswith("https://"):
        embed["thumbnail"] = {"url": img}
    return embed


def build_test_embed():
    return {
        "title": "🔗 디스코드 자동 연동 완료!",
        "description": "연동 완료! 이제 3시간마다 새 공식 뉴스·유튜브·보도 소식이 여기에 자동으로 올라와요.",
        "url": SITE_URL,
        "color": 0x5865F2,
        "fields": [
            {"name": "사이트", "value": SITE_URL},
            {"name": "업데이트", "value": "3시간마다 자동 (새 소식만 · 한 번에 최대 5건)"},
        ],
        "footer": {"text": "러브라이브 뉴스 · Oshitsuu 자동 알림"},
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="러브라이브 뉴스 → 디스코드 웹훅 새 소식 알림")
    ap.add_argument("--new", default=DEFAULT_NEW, help="새로 수집한 news.json 경로")
    ap.add_argument("--old-url", default=DEFAULT_OLD_URL, help="직전 배포된 live news.json URL")
    ap.add_argument("--old-file", default="", help="live를 못 가져올 때 대신 비교할 이전 news.json 경로")
    ap.add_argument("--limit", type=int, default=MAX_LIMIT, help="한 번에 보낼 최대 건수 (기본 5)")
    ap.add_argument("--sleep", type=float, default=0.6, help="전송 사이 대기(초)")
    ap.add_argument("--test", action="store_true", help="연동 확인용 테스트 메시지 1건만 전송")
    ap.add_argument("--dry-run", action="store_true", help="실제 전송 없이 결과만 출력")
    ap.add_argument("--no-old-fetch", action="store_true", help="--old-url을 가져오지 않고 --old-file만 사용")
    args = ap.parse_args(argv)

    webhook = (os.environ.get("DISCORD_WEBHOOK_URL") or "").strip()
    if not webhook:
        log("DISCORD_WEBHOOK_URL 이 설정되지 않아 건너뜁니다.")
        return 0

    if args.test:
        if args.dry_run:
            log("dry-run: 테스트 임베드 1건을 보낼 예정입니다.")
            return 0
        ok, note = post_json(webhook, {"embeds": [build_test_embed()], "allowed_mentions": {"parse": []}})
        log("테스트 메시지 전송 %s (%s)" % ("성공" if ok else "실패", redact(note, webhook)))
        return 0 if ok else 1

    if not os.path.exists(args.new):
        log("새 news.json이 없어 건너뜁니다: %s" % args.new)
        return 0
    try:
        new_items = load_items(args.new)
    except Exception as e:  # noqa: BLE001
        log("새 news.json을 읽지 못했어요: %s" % describe_error(e))
        return 1

    old_items = None
    if not args.no_old_fetch:
        old_items = fetch_old_items(args.old_url)
    if old_items is None and args.old_file and os.path.exists(args.old_file):
        try:
            old_items = load_items(args.old_file)
            log("대신 이전 스냅샷과 비교합니다: %s (%d건)" % (args.old_file, len(old_items)))
        except Exception as e:  # noqa: BLE001
            log("이전 스냅샷을 읽지 못했어요: %s" % describe_error(e))
    if old_items is None:
        log("비교할 이전 목록이 없어 첫 실행으로 간주하고 알림을 건너뜁니다 (오래된 소식 스팸 방지).")
        return 0

    old_ids = set()
    old_urls = set()
    for it in old_items:
        if it.get("id"):
            old_ids.add(str(it["id"]))
        cu = canon_url(it.get("url"))
        if cu:
            old_urls.add(cu)

    fresh = []
    seen = set()
    for it in new_items:
        iid = str(it.get("id") or "")
        cu = canon_url(it.get("url"))
        if not iid and not cu:
            continue
        if (iid and iid in old_ids) or (cu and cu in old_urls):
            continue
        key = iid or cu
        if key in seen:
            continue
        seen.add(key)
        fresh.append(it)

    log("이전 %d건 · 새 목록 %d건 → 새 항목 %d건" % (len(old_items), len(new_items), len(fresh)))
    if not fresh:
        log("새 소식이 없어 디스코드에 보낼 게 없어요.")
        return 0

    # 최신순: 날짜 내림차순 → 같은 날짜면 공식 소식 우선 (동률은 원래 순서 유지)
    fresh.sort(key=lambda x: (x.get("date") or "", SOURCE_PRIO.get(x.get("sourceId"), 0)), reverse=True)
    limit = max(1, min(args.limit, MAX_LIMIT))
    to_post = fresh[:limit]
    skipped = len(fresh) - len(to_post)

    ok_count = 0
    for n, it in enumerate(to_post, 1):
        embed = build_item_embed(it)
        if args.dry_run:
            log("dry-run %d/%d: [%s] %s" % (n, len(to_post), embed["author"]["name"], embed["title"]))
            ok_count += 1
            continue
        ok, note = post_json(webhook, {"embeds": [embed], "allowed_mentions": {"parse": []}})
        if ok:
            ok_count += 1
            log("%d/%d 전송 성공: %s" % (n, len(to_post), truncate(it.get("title"), 70)))
        else:
            log("%d/%d 전송 실패: %s" % (n, len(to_post), redact(note, webhook)))
        if n < len(to_post):
            time.sleep(max(0.0, args.sleep))

    if skipped > 0:
        log("한 번에 최대 %d건까지만 보내서 나머지 %d건은 다음 실행으로 넘어가요." % (limit, skipped))
    log("완료: %d/%d건 전송" % (ok_count, len(to_post)))
    return 0 if ok_count == len(to_post) else 1


if __name__ == "__main__":
    sys.exit(main())
