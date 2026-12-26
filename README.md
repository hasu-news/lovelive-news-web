# 러브라이브 뉴스 — 실시간 피드 사이트 (GitHub Pages)

> **비공식 팬메이드 정리 · 원문 및 저작권은 각 공식 출처에 있습니다**
> 러브라이브! 시리즈의 공식 사이트 · 공식 YouTube · Google 뉴스에 공개된 소식을 모아 보여 주는 팬 제작 뉴스 피드야.

서버가 필요 없는 **정적 웹사이트**야. 저장소 루트의 `index.html` · `news.json` · `.nojekyll` · `scripts/update_news.py`를 zip 없이 일반 파일 그대로 올리면,
GitHub Actions(`.github/workflows/deploy.yml`)가 3시간마다 `scripts/update_news.py`로 `news.json`을 새로 수집해 GitHub Pages로 배포해.

## 구성

```
lovelive-news-site/                 ← 저장소 hasu-news/lovelive-news-web 루트에 그대로 올리는 파일들
├─ index.html                       # UI (HTML/CSS/JS 자체 포함) + 내장 큐레이션·폴백 데이터
├─ news.json                        # 실시간 수집 데이터 (47건, 2026-12-25 21:01 KST 스냅샷)
├─ .nojekyll                        # GitHub Pages에서 Jekyll 처리 건너뛰기
├─ scripts/
│  └─ update_news.py                # 표준 라이브러리만으로 news.json을 갱신하는 수집 스크립트
├─ .github/workflows/
│  └─ deploy.yml                    # 실제 배포 워크플로 (zip 압축 해제 없이 일반 파일을 _site로 복사)
└─ README.md
```

> 예전에는 저장소 루트의 `lovelive-news-site.zip`을 풀어서 배포했지만, 3단계에서 zip 없이 **일반 파일 커밋·배포** 구조로 정리했어.
> 실제로 동작하는 워크플로는 `deploy.yml` 하나뿐이고, 초기 초안 `update-and-deploy.yml`은 삭제했어(원격에는 없었음).
> 외부 알림 전송 기능도 저장소 어디에도 없어.

## 데이터가 흐르는 방식

1. `.github/workflows/deploy.yml`이 `push`(main) · 3시간마다(`17 */3 * * *`) · 수동 실행(`workflow_dispatch`)으로 돈다.
2. 체크아웃 → Python 3.12 준비 → `_site` 폴더에 `index.html` · `news.json` · `.nojekyll` · `scripts/update_news.py`를 그대로 복사한 뒤
   `python3 _site/scripts/update_news.py --out _site/news.json`을 실행해 최신 소식을 다시 수집한다 (실패하면 기존 `news.json` 유지).
3. `_site`를 GitHub Pages에 배포한다 (Source: **GitHub Actions**). 워크플로가 `news.json`을 저장소에 다시 커밋하지는 않는다.
4. 브라우저에서 `index.html`이 열리면 `./news.json?t=<timestamp>`를 `fetch(…, {cache:"no-store"})`로 불러와
   내장 큐레이션 25건 + 실시간 항목을 합쳐 최신순으로 보여 줘. 같은 출처라 CORS 문제 없어.
5. **실시간 새로고침** 버튼을 누르면 다시 `./news.json?t=…`를 요청!
6. 오프라인 · `file://`로 직접 열었을 때는 `index.html`에 내장된 폴백 데이터(`EMBEDDED_FALLBACK`)로 그대로 동작.
7. Android WebView 앱(`lovelive-news-apk`)에서는 `AndroidNet` 브리지를 감지해 기기에서 직접 공식 엔드포인트를 수집해.

### 요약문·언어 표시 규칙

- **반복 기본 요약문은 만들지도, 보여 주지도 않아.**
  `update_news.py`는 본문 발췌가 없는 공식 기사와 Google 뉴스 항목에 기본 요약문을 넣지 않아(빈 문자열).
  화면(`index.html`)도 예전 `news.json`·캐시에 남아 있는 "공식 사이트에 새로 올라온 소식이야…",
  "「○○」 보도 · Google 뉴스에서 모은…" 같은 boilerplate 요약문이면 카드에 그리지 않아(빈 `<p>` 여백도 없음).
  고유한 내용이 있는 요약문(큐레이션 요약 · 공식 기사 본문 발췌 · YouTube 설명 발췌)은 그대로 표시해.
- **일본어 원문 제목 `JA` 배지**: 원문 제목이 일본어(가나·한자)인 항목은 한국어·영어 화면에서 제목 위 메타 영역에 작은 `JA` 배지를 달아.
  화면 언어가 日本語(ja)일 때는 화면 자체가 일본어라 배지를 생략해.

### 초기 데이터에 들어 있는 것

- 큐레이션 25건: 한국어·일본어·영어 요약 + 공식 링크 (`index.html`의 `CURATED`)
- 실시간 47건 (`news.json`): 공식 뉴스 17 · Google 뉴스 14 · 공식 YouTube 16
- 병합 후 중복(같은 URL·제목) 제거 → 화면에는 25 + 42 = 67건

## 실시간 수집 소스 (2026-12-25 기준 확인)

| 소스 | URL |
|---|---|
| 러브라이브! 공식 뉴스 1·2페이지 | `https://www.lovelive-anime.jp/news/` · `https://www.lovelive-anime.jp/news/?page=2` (+ 상위 6건 본문 발췌) |
| Google 뉴스 RSS (일본어) | `https://news.google.com/rss/search?q=ラブライブ&hl=ja&gl=JP&ceid=JP:ja` |
| Love Live! 시리즈 공식 YouTube | `https://www.youtube.com/feeds/videos.xml?channel_id=UCTkyJbRhal4voLZxmdRSssQ` |
| 하스노소라 공식 YouTube | `https://www.youtube.com/feeds/videos.xml?channel_id=UCxUgvwrVfqVpyak4cuKcevQ` |
| 이키즈라이부! 공식 YouTube | `https://www.youtube.com/feeds/videos.xml?channel_id=UCq_7z6POLhgDXWSxUYPYRmg` |

## GitHub Pages 배포 (현재 구조)

원격 저장소는 이미 있어: `https://github.com/hasu-news/lovelive-news-web` → `https://hasu-news.github.io/lovelive-news-web/`.

1. 이 폴더의 내용을 저장소 루트에 그대로 올려: `index.html`, `news.json`, `.nojekyll`, `scripts/update_news.py`, `.github/workflows/deploy.yml`, `README.md`.
2. 저장소 루트에 있던 예전 `lovelive-news-site.zip`은 지워 (이제 안 써).
3. 저장소 **Settings → Pages → Build and deployment → Source**가 **GitHub Actions**인지 확인.
4. Actions 탭에서 **Deploy Love Live News**가 돈다 (`Run workflow`로 직접 실행 가능). 끝나면 사이트가 갱신돼.

## 로컬에서 미리 보기

```bash
cd lovelive-news-site
python3 -m http.server 8080
# 브라우저에서 http://localhost:8080/ 열기
```

`index.html`을 파일로 바로 열어도(`file://`) 내장 데이터로 동작해 (실시간 동기화는 서버/GitHub Pages에서만).

## 수동으로 데이터 갱신하기

```bash
python3 scripts/update_news.py                # news.json 갱신 (외부 패키지 불필요)
python3 scripts/update_news.py --max-google 15 --max-youtube 6 --details 6
```

## UI 메모

- 일본 엔터 미디어풍 에디토리얼 디자인: 라이트 `#F5F6F8` + 흰 카드 / 다크 `#0A0F16` + `#111923` 카드, 딥네이비 `#0F2744`, SUIT Variable · Noto Sans/Serif JP
- 상단 고정 바 + KST/JST 시계 + 언어(한국어 · 日本語 · English) 전환
- 홈: 톱 기사(리드) + 주요 헤드라인, 최신 뉴스 6건(모바일은 작은 썸네일 목록), 다가오는 일정(타임라인 + 월간 달력), 시리즈별 뉴스, 음반·유닛·SNS 탐색 탭
- 모바일(≤680px): 본문/메타/배지 글씨 12px 이상, 주요 버튼·탭·입력 터치 영역 44px, 가로 넘침 없음
- 그룹/주제 필터 칩, 검색, 저장(북마크) · 읽음 표시는 `localStorage`에 기기별로 저장 (`llnews_*`)
- 카드의 **공식 원문 보기**(공식 뉴스) / **원문 보기** 링크는 각 카드 하단에 강조 표시
- 라이트/다크는 OS 설정을 따르고, 상단 달/해 버튼으로 수동 전환 가능
