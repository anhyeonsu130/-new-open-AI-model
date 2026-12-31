"""루티의 기억 장치: 웹에서 읽은 글을 SQLite 파일 하나에 저장하고 검색합니다."""
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone

CHUNK_SIZE = 800
_WORD = re.compile(r"[0-9a-z]+|[가-힣]+|[ぁ-んァ-ヶ一-龯]+")
# 낱말 끝에 붙는 조사 (긴 것부터 확인)
_PARTICLES = ("이라는", "이란", "라는", "에서", "으로", "은", "는", "이", "가",
              "을", "를", "의", "에", "란", "로", "과", "와", "도")


def variants(word):
    """'김치가' -> {'김치가', '김치'}: 조사가 붙어도 찾을 수 있게 합니다."""
    for particle in _PARTICLES:
        if word.endswith(particle) and len(word) - len(particle) >= 2:
            return {word, word[:-len(particle)]}
    return {word}


def tokens(text):
    """한글은 두 글자씩 잘라 색인합니다. 별도 형태소 분석기가 필요 없습니다."""
    out = []
    for word in _WORD.findall(text.lower()):
        if word.isascii() or len(word) == 1:
            out.append(word)
        else:
            out.extend(word[i:i + 2] for i in range(len(word) - 1))
    return out


def chunks(text, size=CHUNK_SIZE):
    buf = ""
    for para in text.split("\n"):
        while len(para) > size:
            if buf:
                yield buf
                buf = ""
            yield para[:size]
            para = para[size - 100:]  # 앞뒤 문맥이 끊기지 않게 겹칩니다.
        if buf and len(buf) + len(para) + 1 > size:
            yield buf
            buf = ""
        buf = f"{buf}\n{para}" if buf else para
    if buf:
        yield buf


class Memory:
    def __init__(self, path="ruti_memory.db"):
        self.path = str(path)
        with self._db() as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS pages(url TEXT PRIMARY KEY, title TEXT, learned_at TEXT)")
            db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS chunks USING fts5("
                       "grams, body UNINDEXED, url UNINDEXED, title UNINDEXED)")

    def _db(self):
        return closing(sqlite3.connect(self.path, timeout=15))

    def add(self, url, title, text):
        """같은 주소를 다시 배우면 새 내용으로 바꿉니다. 저장한 조각 수를 돌려줍니다."""
        parts = list(chunks(text))
        if not parts:
            return 0
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._db() as db, db:
            db.execute("DELETE FROM chunks WHERE url = ?", (url,))
            db.executemany("INSERT INTO chunks VALUES (?, ?, ?, ?)",
                           [(" ".join(tokens(f"{title}\n{p}")), p, url, title) for p in parts])
            db.execute("INSERT OR REPLACE INTO pages VALUES (?, ?, ?)", (url, title, now))
        return len(parts)

    def search(self, keywords, limit=4):
        """관련 조각을 찾습니다. coverage는 핵심어 중 몇 %가 들어 있는지입니다.

        mine은 직접 가르친(위키백과가 아닌) 글, exact는 제목이 핵심어와 같은 글입니다.
        """
        grams = {t for word in keywords for v in variants(word) for t in tokens(v)}
        if not grams:
            return []
        match = " OR ".join(f'"{g}"' for g in grams)
        with self._db() as db:
            rows = db.execute("SELECT body, url, title, bm25(chunks), rowid FROM chunks "
                              "WHERE chunks MATCH ? ORDER BY bm25(chunks) LIMIT 50", (match,)).fetchall()
        hits = []
        for body, url, title, score, order in rows:
            haystack = f"{title}\n{body}".lower()
            found = sum(any(v in haystack for v in variants(w)) for w in keywords)
            coverage = found / len(keywords)
            if coverage >= 0.5:
                base = title.removesuffix(" - 위키백과").lower()
                hits.append({"text": body, "url": url, "title": title,
                             "coverage": coverage, "score": score, "order": order,
                             "mine": ".wikipedia.org/" not in url,
                             "exact": any(base in variants(w) for w in keywords)})
        # 제목이 같은 글은 첫머리(정의)부터 보여줍니다.
        hits.sort(key=lambda h: (-h["coverage"], not h["mine"], not h["exact"],
                                 h["order"] if h["exact"] else 0, h["score"]))
        return hits[:limit]

    def pages(self, limit=100):
        with self._db() as db:
            rows = db.execute("SELECT url, title, learned_at FROM pages "
                              "ORDER BY learned_at DESC LIMIT ?", (limit,)).fetchall()
        return [{"url": u, "title": t, "learned_at": a} for u, t, a in rows]

    def count(self):
        with self._db() as db:
            return db.execute("SELECT COUNT(*) FROM pages").fetchone()[0]

    def forget(self, url):
        with self._db() as db, db:
            db.execute("DELETE FROM chunks WHERE url = ?", (url,))
            return db.execute("DELETE FROM pages WHERE url = ?", (url,)).rowcount > 0
