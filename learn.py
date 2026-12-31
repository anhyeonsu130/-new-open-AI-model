"""루티의 학습: 웹 주소를 읽거나, 위키백과에서 주제를 찾아 기억합니다."""
import json
import time
from urllib.parse import quote, urlencode, urlsplit

from . import web

DELAY = 1.0  # 상대 서버에 부담을 주지 않도록 요청 사이에 쉽니다.


def learn_url(memory, url, depth=0, max_pages=10):
    """url을 읽습니다. depth=1이면 같은 사이트의 링크도 따라갑니다."""
    start = web.normalize(url)
    host = urlsplit(start).netloc
    queue, seen, learned, errors = [(start, 0)], {start}, [], []
    requests_made = 0
    while queue and len(learned) < max_pages and requests_made < max_pages * 3:
        current, level = queue.pop(0)
        try:
            web.check_url(current)
            if not web.allowed(current):
                raise web.FetchError("이 사이트는 robots.txt로 수집을 거부합니다.")
            if requests_made:
                time.sleep(DELAY)
            requests_made += 1
            data, ctype, charset, final = web.fetch(current)
            if final != current and not web.allowed(final):
                raise web.FetchError("이 사이트는 robots.txt로 수집을 거부합니다.")
            if ctype not in ("text/html", "application/xhtml+xml", "text/plain"):
                raise web.FetchError(f"글이 아닌 형식({ctype})은 아직 읽지 못합니다.")
            content = web.decode(data, charset)
            if ctype == "text/plain":
                title, text, links = final, web.clean(content), []
            else:
                title, text, links = web.extract(content, final)
            if len(text) < 50:
                raise web.FetchError("읽을 만한 본문이 없습니다.")
        except web.FetchError as e:
            errors.append(f"{current}: {e}")
            continue
        memory.add(final, title, text)
        learned.append({"url": final, "title": title})
        if level < depth:
            for link in links:
                if urlsplit(link).netloc == host and link not in seen:
                    seen.add(link)
                    queue.append((link, level + 1))
    return learned, errors


def _wiki_api(lang, **params):
    # 위키백과는 크롤링 대신 공식 API를 제공합니다.
    params.update(action="query", format="json", formatversion=2)
    data, _, _, _ = web.fetch(f"https://{lang}.wikipedia.org/w/api.php?{urlencode(params)}")
    try:
        return json.loads(data)["query"]
    except (ValueError, KeyError):
        raise web.FetchError("위키백과 응답을 이해하지 못했습니다.")


def learn_wikipedia(memory, topic, limit=3, lang="ko"):
    learned = []
    for item in _wiki_api(lang, list="search", srsearch=topic, srlimit=limit).get("search", []):
        pages = _wiki_api(lang, prop="extracts", explaintext=1, redirects=1,
                          titles=item["title"]).get("pages", [])
        text = web.clean(pages[0].get("extract", "")) if pages else ""
        if not text:
            continue
        title = pages[0]["title"]
        url = f"https://{lang}.wikipedia.org/wiki/{quote(title.replace(' ', '_'))}"
        memory.add(url, f"{title} - 위키백과", text)
        learned.append({"url": url, "title": f"{title} - 위키백과"})
    return learned


def learn(memory, target, depth=0):
    """주소면 그 페이지를, 아니면 위키백과에서 주제를 배웁니다."""
    target = target.strip()
    if target.lower().startswith(("http://", "https://")):
        return learn_url(memory, target, depth=depth)
    try:
        learned = learn_wikipedia(memory, target)
    except web.FetchError as e:
        return [], [str(e)]
    return learned, [] if learned else ["위키백과에서 관련 문서를 찾지 못했습니다."]
