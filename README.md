# 🌱 루티 (Ruti)

웹에서 읽고 배워서 답하는, 누구나 쓰고 고칠 수 있는 오픈소스 AI입니다.

## 어떻게 동작하나요

1. **배우기**: 웹 주소나 주제를 주면 글을 읽어 `ruti_memory.db`에 저장합니다.
2. **찾기**: 질문이 오면 저장한 글에서 관련 부분을 찾습니다. 모자라면 한국어 위키백과에서 스스로 배웁니다.
3. **답하기**: 공개 모델 [Gemma 4](https://ollama.com/library/gemma4)(Apache 2.0)가 찾은 글을 바탕으로 출처와 함께 답합니다.

모델 자체를 다시 훈련하는 것은 아닙니다. 지식이 '기억 파일'에 쌓이는 방식(검색 증강 생성, RAG)이라
그래픽카드 없이도 시작할 수 있고, 틀린 내용은 지울 수 있고, 출처를 확인할 수 있습니다.

## 웹 버전 (설치 없이)

`docs/index.html` 파일 하나로 된 웹사이트입니다. 서버가 없어도 되고, GitHub Pages로 무료 주소를 만들 수 있습니다.

1. [GitHub](https://github.com) 가입 후 **New repository** → 이름 `ruti`, **Public**
2. **Add file → Upload files**로 `index.html`을 올리고 **Commit changes**
   (폴더 전체를 올렸다면 3번에서 `/docs`를 고르세요)
3. **Settings → Pages** → Branch `main`, 폴더 `/(root)` → **Save**
4. 몇 분 뒤 `https://내아이디.github.io/ruti/` 주소를 누구에게나 공유

파이썬 버전과 다른 점:

- 배운 내용은 **방문자 각자의 브라우저에만** 저장됩니다. 다른 사람과 나누지 않습니다.
- 웹 주소를 직접 읽지는 못합니다(브라우저 보안 제한). 위키백과 주제 배우기와 글 붙여넣기를 씁니다.
- 'AI 두뇌'를 켜지 않으면 찾은 문장을 그대로 보여줍니다. 켜면 Gemma 4가 기기 안에서 답합니다.
  WebGPU를 지원하는 브라우저가 필요하고, 처음에 수 GB를 내려받습니다.

아래는 **파이썬 버전** 설명입니다.

## 시작하기 (PC 필요)

1. [Python](https://www.python.org/downloads/) 3.10 이상 설치 (Windows는 설치할 때 "Add to PATH" 체크)
2. [Ollama](https://ollama.com/download) 설치 후 터미널에서 모델 받기 (약 9.6GB)

       ollama pull gemma4:e4b

3. 압축을 푼 `ruti` 폴더에서 실행

       python run.py

   브라우저에서 http://localhost:8000 을 엽니다. (Mac·Linux는 `python3`)

추가로 설치할 파이썬 패키지는 없습니다. PC가 느리면 더 작은 모델을 쓰세요.

    ollama pull gemma4:e2b
    python run.py --model gemma4:e2b

## 터미널에서 쓰기

    python run.py learn 광합성                      # 위키백과에서 주제 배우기
    python run.py learn https://example.com/글      # 웹페이지 배우기
    python run.py learn https://example.com --depth 1   # 링크도 따라가기 (최대 10쪽)
    python run.py ask "광합성이 뭐야?"
    python run.py list
    python run.py forget 지울_주소

## 모두가 쓸 수 있게 하기

**코드 공개**: 이 폴더를 GitHub 공개 저장소에 올리면 누구나 내려받아 쓸 수 있습니다. (MIT 라이선스)
`ruti_memory.db`는 `.gitignore`에 있어 올라가지 않습니다.

**서버로 열기**

    python run.py --public

- 실행할 때 나오는 **관리자 암호**를 아는 사람만 가르칠 수 있습니다. (고정하려면 `RUTI_ADMIN_TOKEN` 환경 변수)
- 질문은 누구나 할 수 있고, 한 사람당 1분에 10번으로 제한됩니다. 모르는 내용은 위키백과에서만 자동으로 배웁니다.
- 이 서버는 **체험용**입니다. 인터넷에 정식으로 열기 전에는 HTTPS를 처리하는 앞단 서버(Caddy, Nginx 등)를 두고,
  접속 기록·사용량 제한을 점검하세요. 앞단 서버를 두면 모든 접속이 한 사람으로 계산되므로 제한은 앞단에서 거세요.

## 지켜야 할 것

- 루티는 `robots.txt`를 확인하고 요청 사이에 쉬면서 읽습니다. `RUTI_CONTACT` 환경 변수에 연락처를 넣어 주세요.
- 읽을 수 있다고 마음대로 써도 되는 글은 아닙니다. 사이트 이용약관과 저작권을 확인하고, 개인정보는 배우지 마세요.
- 위키백과 내용은 CC BY-SA 라이선스이므로 출처 표시를 지우지 마세요.
- AI의 답은 틀릴 수 있으니 중요한 일은 출처를 확인하세요.

## 아직 못 하는 것

- 실시간 정보(날씨, 주가 등), PDF·이미지 읽기, 자바스크립트로만 그려지는 페이지
- 앞 대화를 기억하기 (질문마다 따로 답합니다)
- 검색은 글자 일치 방식이라 같은 뜻의 다른 표현은 놓칠 수 있습니다.

## 다음 단계

1. 대화 이어가기
2. 뜻으로 찾기(임베딩 검색)
3. PDF 읽기
4. 루티 말투를 모델에 미세조정(파인튜닝)

## 테스트

    python -m unittest discover -s tests
