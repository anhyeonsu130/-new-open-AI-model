"""브라우저에서 루티와 대화하는 웹 서버입니다. 파이썬 기본 기능만 사용합니다."""
import hmac
import json
import threading
import time
from collections import defaultdict, deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from . import brain
from .learn import learn

PAGE = Path(__file__).with_name("page.html")
RATE_LIMIT = 10  # 공개 모드에서 한 사람당 1분 질문 수


def make_server(memory, host, port, public=False, admin_token=""):
    history = defaultdict(deque)
    lock = threading.Lock()
    busy = threading.BoundedSemaphore(2)  # 모델을 동시에 돌리는 최대 수

    def too_many(ip):
        now = time.time()
        with lock:
            if len(history) > 10_000:
                history.clear()
            recent = history[ip]
            while recent and now - recent[0] > 60:
                recent.popleft()
            if len(recent) >= RATE_LIMIT:
                return True
            recent.append(now)
        return False

    class Handler(BaseHTTPRequestHandler):
        timeout = 30

        def _send(self, status, body, ctype="application/json"):
            data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", f"{ctype}; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'")
            self.end_headers()
            self.wfile.write(data)

        def _host_ok(self):
            # 내 컴퓨터 전용일 때는 다른 도메인을 통한 접근(DNS rebinding)을 막습니다.
            if public:
                return True
            try:
                return urlsplit("//" + self.headers.get("Host", "")).hostname in ("localhost", "127.0.0.1", "::1")
            except ValueError:
                return False

        def do_GET(self):
            if not self._host_ok():
                return self._send(403, {"error": "허용되지 않은 접근입니다."})
            if self.path == "/":
                return self._send(200, PAGE.read_bytes(), "text/html")
            if self.path == "/favicon.ico":
                return self._send(200, b"", "image/x-icon")
            if self.path == "/api/status":
                return self._send(200, {"pages": memory.count(), "model": brain.MODEL, "public": public})
            if self.path == "/api/pages":
                return self._send(200, {"pages": memory.pages(30)})
            self._send(404, {"error": "없는 주소입니다."})

        def do_POST(self):
            # JSON만 받으면 다른 웹사이트가 몰래 요청을 보낼 수 없습니다.
            if not self._host_ok() or self.headers.get_content_type() != "application/json":
                return self._send(403, {"error": "허용되지 않은 접근입니다."})
            try:
                length = int(self.headers.get("Content-Length", ""))
                if not 0 < length <= 10_000:
                    raise ValueError
                data = json.loads(self.rfile.read(length))
                field = {"/api/ask": "question", "/api/learn": "target"}[self.path]
                value = data[field].strip()
                if not 0 < len(value) <= 500:
                    raise ValueError
            except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
                return self._send(400, {"error": "1~500자로 입력해 주세요."})

            if public and too_many(self.client_address[0]):
                return self._send(429, {"error": "질문이 너무 많아요. 1분 뒤에 다시 해 주세요."})
            if self.path == "/api/learn" and public:
                # 아무나 가르치면 거짓 정보가 섞일 수 있어 관리자만 허용합니다.
                given = str(data.get("token", "")).encode()
                if not admin_token or not hmac.compare_digest(given, admin_token.encode()):
                    return self._send(403, {"error": "관리자 암호가 맞지 않습니다."})

            if not busy.acquire(blocking=False):
                return self._send(503, {"error": "루티가 바빠요. 잠시 뒤에 다시 해 주세요."})
            try:
                if self.path == "/api/ask":
                    result = brain.answer(memory, value)
                else:
                    learned, errors = learn(memory, value)
                    result = {"learned": learned, "errors": errors}
                self._send(200, result)
            except Exception as e:  # 서버가 죽지 않고 원인을 터미널에 남깁니다.
                print(f"오류: {e!r}")
                self._send(500, {"error": "처리 중 문제가 생겼어요."})
            finally:
                busy.release()

    return ThreadingHTTPServer((host, port), Handler)
