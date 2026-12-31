#!/usr/bin/env python3
"""루티 실행 파일.  python run.py  를 실행하고 http://localhost:8000 을 여세요."""
import argparse
import os
import secrets
import sys

from ruti import brain
from ruti.learn import learn
from ruti.memory import Memory
from ruti.server import make_server


def main():
    parser = argparse.ArgumentParser(description="루티: 웹에서 배우는 오픈소스 AI")
    parser.add_argument("--model", help=f"Ollama 모델 이름 (기본: {brain.MODEL})")
    parser.add_argument("--db", default=os.environ.get("RUTI_DB", "ruti_memory.db"), help="기억 파일")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--public", action="store_true", help="다른 사람도 접속할 수 있게 열기")
    sub = parser.add_subparsers(dest="command")
    p = sub.add_parser("learn", help="웹 주소나 주제 배우기")
    p.add_argument("target")
    p.add_argument("--depth", type=int, default=0, choices=[0, 1, 2], help="링크를 몇 단계 따라갈지")
    sub.add_parser("ask", help="터미널에서 질문하기").add_argument("question")
    sub.add_parser("list", help="배운 문서 보기")
    sub.add_parser("forget", help="배운 문서 지우기").add_argument("url")
    args = parser.parse_args()

    if args.model:
        brain.MODEL = args.model
    memory = Memory(args.db)

    if args.command == "learn":
        learned, errors = learn(memory, args.target, depth=args.depth)
        for page in learned:
            print(f"배움: {page['title']}  {page['url']}")
        for message in errors:
            print(f"실패: {message}", file=sys.stderr)
    elif args.command == "ask":
        result = brain.answer(memory, args.question)
        print(result["answer"])
        for i, source in enumerate(result["sources"], 1):
            print(f"  [{i}] {source['title']}  {source['url']}")
        for note in result["notes"]:
            print(f"주의: {note}", file=sys.stderr)
    elif args.command == "list":
        for page in memory.pages(1000):
            print(f"{page['learned_at'][:10]}  {page['title']}  {page['url']}")
    elif args.command == "forget":
        print("지웠습니다." if memory.forget(args.url) else "그런 문서가 없습니다.")
    else:
        token = ""
        if args.public:
            token = os.environ.get("RUTI_ADMIN_TOKEN") or secrets.token_urlsafe(12)
            print(f"공개 모드입니다. 가르칠 때 쓸 관리자 암호: {token}")
        server = make_server(memory, "0.0.0.0" if args.public else "127.0.0.1",
                             args.port, args.public, token)
        print(f"루티가 켜졌어요: http://localhost:{args.port}   (끄기: Ctrl+C)")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\n안녕!")
        finally:
            server.server_close()


if __name__ == "__main__":
    main()
