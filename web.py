"""웹 페이지를 안전하게 가져오고 본문만 뽑아냅니다."""
import http.client
import ipaddress
import os
import re
import socket
import time
import zlib
from html.parser import HTMLParser
from urllib import error, request, robotparser
from urllib.parse import quote, urljoin, urlsplit, urlunsplit

MAX_BYTES = 2_000_000
TIMEOUT = 15
BOT_NAME = "RutiBot"

# 사이트 운영자가 연락할 수 있도록 RUTI_CONTACT에 이메일이나 GitHub 주소를 넣어 주세요.
_contact = os.environ.get("RUTI_CONTACT", "").encode("ascii", "ignore").decode().strip()
USER_AGENT = f"{BOT_NAME}/0.1 (open-source learning assistant{'; ' + _contact if _contact else ''})"


class FetchError(Exception):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


def normalize(url):
    """한글 주소를 인코딩하고 # 뒷부분을 버립니다."""
    try:
        p = urlsplit(url.strip())
        netloc = p.netloc if p.netloc.isascii() else p.netloc.encode("idna").decode()
    except (ValueError, UnicodeError):
        raise FetchError("올바른 주소가 아닙니다.")
    safe = "/%:@!$&'()*+,;=-._~"
    return urlunsplit((p.scheme.lower(), netloc, quote(p.path, safe=safe),
                       quote(p.query, safe=safe + "?"), ""))


def check_url(url):
    """내 컴퓨터나 내부망을 읽게 만드는 공격(SSRF)을 막습니다."""
    try:
        p = urlsplit(url)
        if p.scheme not in ("http", "https") or not p.hostname or p.username or p.password:
            raise FetchError("http 또는 https 웹 주소만 읽을 수 있습니다.")
        port = p.port or (443 if p.scheme == "https" else 80)
        infos = socket.getaddrinfo(p.hostname, port, proto=socket.IPPROTO_TCP)
    except (OSError, ValueError):
        raise FetchError("주소를 찾을 수 없습니다.")
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        ip = getattr(ip, "ipv4_mapped", None) or ip
        if not ip.is_global or ip.is_multicast:
            raise FetchError("내부 네트워크 주소는 읽을 수 없습니다.")


class _SafeRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url):
    """(내용 bytes, 콘텐츠 종류, 문자셋, 최종 주소)를 돌려줍니다."""
    url = normalize(url)
    check_url(url)
    opener = request.build_opener(_SafeRedirect)
    req = request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with opener.open(req, timeout=TIMEOUT) as res:
            data = res.read(MAX_BYTES)
            if res.headers.get("Content-Encoding", "").lower() == "gzip":
                data = zlib.decompressobj(16 + zlib.MAX_WBITS).decompress(data, MAX_BYTES)
            return (data, res.headers.get_content_type(),
                    res.headers.get_content_charset(), res.geturl())
    except error.HTTPError as e:
        raise FetchError(f"페이지가 {e.code} 오류를 돌려줬습니다.", e.code)
    except (error.URLError, OSError, ValueError, http.client.HTTPException, zlib.error) as e:
        raise FetchError(f"페이지를 가져오지 못했습니다: {e}")


def decode(data, charset=None):
    if not charset:
        m = re.search(rb"charset\s*=\s*[\"']?([A-Za-z0-9_-]+)", data[:4096], re.I)
        charset = m.group(1).decode() if m else "utf-8"
    if charset.lower().replace("_", "-") in ("euc-kr", "ks-c-5601-1987"):
        charset = "cp949"  # 오래된 한국 사이트
    try:
        return data.decode(charset, errors="replace")
    except LookupError:
        return data.decode("utf-8", errors="replace")


_robots_cache = {}


def allowed(url):
    """사이트의 robots.txt가 수집을 허용하는지 확인합니다."""
    p = urlsplit(url)
    site = f"{p.scheme}://{p.netloc}"
    cached = _robots_cache.get(site)
    if not cached or time.time() - cached[0] > 3600:
        rules = robotparser.RobotFileParser()
        try:
            data, _, charset, _ = fetch(site + "/robots.txt")
            rules.parse(decode(data, charset).splitlines())
        except FetchError as e:
            # robots.txt가 없으면 허용, 접근 거부나 서버 장애면 수집하지 않습니다.
            missing = e.status is not None and 400 <= e.status < 500 and e.status not in (401, 403, 429)
            rules.parse([] if missing else ["User-agent: *", "Disallow: /"])
        cached = _robots_cache[site] = (time.time(), rules)
    return cached[1].can_fetch(BOT_NAME, url)


class _Extractor(HTMLParser):
    SKIP = {"script", "style", "noscript", "template", "svg", "nav", "header",
            "footer", "aside", "button", "select", "iframe"}
    BLOCK = {"p", "div", "section", "article", "main", "li", "br", "tr", "pre",
             "blockquote", "table", "ul", "ol", "dt", "dd",
             "h1", "h2", "h3", "h4", "h5", "h6"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title, self.body, self.main, self.links = [], [], [], []
        self._skip = self._main = 0
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            href = dict(attrs).get("href")
            if href:
                self.links.append(href)
        if tag in self.SKIP:
            self._skip += 1
        elif tag in ("article", "main"):
            self._main += 1
        elif tag == "title":
            self._in_title = True
        if tag in self.BLOCK:
            self._add("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self._skip = max(0, self._skip - 1)
        elif tag in ("article", "main"):
            self._main = max(0, self._main - 1)
        elif tag == "title":
            self._in_title = False
        if tag in self.BLOCK:
            self._add("\n")

    def handle_data(self, data):
        if self._in_title:
            self.title.append(data)
        else:
            self._add(data)

    def _add(self, text):
        if not self._skip:
            self.body.append(text)
            if self._main:
                self.main.append(text)


def clean(text):
    lines = (re.sub(r"[ \t\r\f\v\xa0]+", " ", line).strip() for line in text.split("\n"))
    return "\n".join(line for line in lines if line)


def extract(html, base_url):
    """(제목, 본문, 링크 목록)"""
    parser = _Extractor()
    parser.feed(html)
    parser.close()
    main = clean("".join(parser.main))
    text = main if len(main) >= 200 else clean("".join(parser.body))
    links = []
    for href in parser.links:
        try:
            links.append(urljoin(base_url, href).split("#")[0])
        except ValueError:
            pass
    return clean("".join(parser.title)) or base_url, text, links
