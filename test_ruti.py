"""python -m unittest discover -s tests   (인터넷과 Ollama 없이 실행됩니다)"""
import json
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock
from urllib import error, request

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ruti import brain, learn, web  # noqa: E402
from ruti.memory import Memory, chunks  # noqa: E402
from ruti.server import make_server  # noqa: E402

KIMCHI = "김치는 배추나 무를 소금에 절인 뒤 양념을 버무려 발효시킨 한국의 전통 음식이다."


def fake_wiki(url):
    if "list=search" in url:
        body = {"query": {"search": [{"title": "김치"}]}}
    else:
        body = {"query": {"pages": [{"title": "김치", "extract": KIMCHI}]}}
    return json.dumps(body).encode(), "application/json", "utf-8", url


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.memory = Memory(Path(self.tmp.name) / "m.db")

    def tearDown(self):
        self.tmp.cleanup()


class WebTest(unittest.TestCase):
    def test_blocks_internal_addresses(self):
        for url in ["http://127.0.0.1/", "http://localhost:11434/", "http://10.0.0.1/",
                    "http://169.254.169.254/", "http://[::1]/", "http://[::ffff:127.0.0.1]/",
                    "file:///etc/passwd", "http://user:pw@example.com/"]:
            with self.subTest(url=url), self.assertRaises(web.FetchError):
                web.check_url(url)

    def test_extracts_body_only(self):
        html = ("<title>제목</title><nav>메뉴</nav><script>alert(1)</script>"
                "<p>본문입니다.</p><a href='/next'>다음</a><footer>바닥</footer>")
        title, text, links = web.extract(html, "https://example.com/a")
        self.assertEqual(title, "제목")
        self.assertIn("본문입니다.", text)
        for junk in ("메뉴", "alert", "바닥"):
            self.assertNotIn(junk, text)
        self.assertEqual(links, ["https://example.com/next"])

    def test_old_korean_encoding(self):
        self.assertEqual(web.decode("한글".encode("cp949"), "euc-kr"), "한글")

    def test_korean_url_is_encoded(self):
        self.assertTrue(web.normalize("https://ko.wikipedia.org/wiki/김치#유래").isascii())

    def test_robots(self):
        rules = b"User-agent: *\nDisallow: /private/"
        web._robots_cache.clear()
        with mock.patch.object(web, "fetch", return_value=(rules, "text/plain", "utf-8", "")):
            self.assertTrue(web.allowed("https://a.example/page"))
            self.assertFalse(web.allowed("https://a.example/private/x"))
        web._robots_cache.clear()
        with mock.patch.object(web, "fetch", side_effect=web.FetchError("x", 503)):
            self.assertFalse(web.allowed("https://b.example/page"))


class MemoryTest(Base):
    def test_korean_search_with_particles(self):
        self.memory.add("https://a", "김치", KIMCHI)
        self.memory.add("https://b", "우주", "우주는 모든 시간과 공간을 말한다.")
        hits = self.memory.search(brain.keywords("김치가 뭐야?"))
        self.assertEqual([h["url"] for h in hits], ["https://a"])
        self.assertEqual(self.memory.search(brain.keywords("자동차 엔진")), [])

    def test_relearn_replaces_and_forget(self):
        self.memory.add("https://a", "t", "처음 내용")
        self.memory.add("https://a", "t", "바뀐 내용")
        self.assertEqual(self.memory.count(), 1)
        self.assertEqual([h["text"] for h in self.memory.search(["내용"])], ["바뀐 내용"])
        self.assertTrue(self.memory.forget("https://a"))
        self.assertEqual(self.memory.search(["내용"]), [])

    def test_long_text_is_split(self):
        parts = list(chunks("가" * 2000 + "\n" + "나" * 100))
        self.assertGreater(len(parts), 2)
        self.assertTrue(all(len(p) <= 800 for p in parts))


class LearnTest(Base):
    def test_auto_learns_when_unknown(self):
        with mock.patch.object(web, "fetch", side_effect=fake_wiki), \
                mock.patch.object(brain, "ask_model", return_value="발효 음식이에요 [1]"):
            result = brain.answer(self.memory, "김치가 뭐야?")
        self.assertEqual(len(result["learned"]), 1)
        self.assertIn("wikipedia.org", result["sources"][0]["url"])

    def test_similar_title_is_not_enough(self):
        self.memory.add("https://ko.wikipedia.org/wiki/x", "김치찌개 - 위키백과", "김치찌개는 김치를 넣은 찌개다.")
        with mock.patch.object(web, "fetch", side_effect=fake_wiki), \
                mock.patch.object(brain, "ask_model", return_value="답"):
            result = brain.answer(self.memory, "김치가 뭐야?")
        self.assertEqual(len(result["learned"]), 1)
        self.assertEqual(result["sources"][0]["title"], "김치 - 위키백과")

    def test_learn_page_and_follow_links(self):
        def fake(url):
            html = f"<title>{url}</title><p>{'내용 ' * 40}</p><a href='/two'>2</a><a href='https://other.example/'>x</a>"
            return html.encode(), "text/html", "utf-8", url

        with mock.patch.object(web, "fetch", side_effect=fake), \
                mock.patch.object(web, "check_url"), \
                mock.patch.object(web, "allowed", return_value=True), \
                mock.patch.object(learn, "DELAY", 0):
            learned, errors = learn.learn_url(self.memory, "https://a.example/one", depth=1)
        self.assertEqual([p["url"] for p in learned],
                         ["https://a.example/one", "https://a.example/two"])
        self.assertEqual(errors, [])


class FakeOllama(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert "<자료>" in body["messages"][1]["content"]
        data = json.dumps({"message": {"content": "가짜 모델의 답 [1]"}}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class ServerTest(Base):
    def start(self, server):
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return f"http://127.0.0.1:{server.server_address[1]}"

    def post(self, url, body, **headers):
        headers.setdefault("Content_Type", "application/json")
        req = request.Request(url, json.dumps(body).encode(),
                              {k.replace("_", "-"): v for k, v in headers.items()})
        opener = request.build_opener(request.ProxyHandler({}))
        try:
            with opener.open(req, timeout=10) as res:
                return res.status, json.load(res)
        except error.HTTPError as e:
            return e.code, None

    def test_ask_end_to_end_and_protections(self):
        self.memory.add("https://a", "김치", KIMCHI)
        ollama = self.start(ThreadingHTTPServer(("127.0.0.1", 0), FakeOllama))
        base = self.start(make_server(self.memory, "127.0.0.1", 0))
        with mock.patch.object(brain, "OLLAMA_URL", ollama):
            status, data = self.post(base + "/api/ask", {"question": "김치가 뭐야?"})
        self.assertEqual((status, data["answer"]), (200, "가짜 모델의 답 [1]"))
        self.assertEqual(data["sources"][0]["url"], "https://a")
        self.assertEqual(self.post(base + "/api/ask", {"question": "x"}, Content_Type="text/plain")[0], 403)
        self.assertEqual(self.post(base + "/api/ask", {"question": "x"}, Host="evil.example")[0], 403)
        self.assertEqual(self.post(base + "/api/ask", {"question": "x" * 600})[0], 400)

    def test_public_learning_needs_password(self):
        base = self.start(make_server(self.memory, "127.0.0.1", 0, public=True, admin_token="secret"))
        self.assertEqual(self.post(base + "/api/learn", {"target": "김치"})[0], 403)
        with mock.patch.object(web, "fetch", side_effect=fake_wiki):
            status, data = self.post(base + "/api/learn", {"target": "김치", "token": "secret"})
        self.assertEqual((status, len(data["learned"])), (200, 1))


if __name__ == "__main__":
    unittest.main()
