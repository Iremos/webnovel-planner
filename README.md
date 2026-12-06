# 웹소설 기획 초안 에이전트

> 본문은 한 줄도 쓰지 않고, 작가의 아이디어와 기존 자료에서 출발해 **셀링포인트 → 로그라인 → 인물 설계 → 시놉시스 → 5막·15단계 장 → 파트·에피소드 → 초반 6화 장면 구성**까지
> 작법 규칙에 맞는 기획안을 **선택지와 근거로 제안**하는 LLM 에이전트입니다. 결정은 작가가 하고, 에이전트는 제안·검수·일관성 관리만 합니다.

![웹 데모: 왼쪽 대화로 고르고, 오른쪽 기획 보드에서 바뀐 칸이 깜빡입니다](docs/demo.gif)

<sub>웹 데모의 '예시 대화 재생' 녹화 (키 없이 볼 수 있는 기록, 76단계). 원본 화질 영상: [`docs/demo.mp4`](docs/demo.mp4) · 바로 써 보려면 [빠르게 써 보기](#빠르게-써-보기)</sub>

> **설치 없이 써 보기 (허깅페이스 Space, 내 키로)**: **[https://huggingface.co/spaces/Iremos/webnovel-planner](https://huggingface.co/spaces/Iremos/webnovel-planner)** · [공개 데모 설명](#공개-데모-허깅페이스-space-byok)
>
> **키 없이 예시만 보기 (재생 데모)**: [https://huggingface.co/spaces/Iremos/webnovel-planner-demo](https://huggingface.co/spaces/Iremos/webnovel-planner-demo): 미리 기록한 예시 대화 재생과 예시 작품(삼국지 방통) 기획 보드만 보는 정적 페이지

## 빠르게 써 보기

공용 서버는 없고, 저장소를 받아 **내 컴퓨터에서** 실행합니다. 작품 데이터는 내 컴퓨터의 `data/` (SQLite)에만 남습니다. Python 3.10 이상이 필요합니다(개발·테스트는 3.15).

**1. 받기 · 가상환경 · 설치**

Windows (PowerShell)

```powershell
git clone https://github.com/Iremos/webnovel-planner.git
cd webnovel-planner
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

macOS / Linux

```bash
git clone https://github.com/Iremos/webnovel-planner.git
cd webnovel-planner
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

PowerShell 이 스크립트 실행을 막으면 `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` 를 한 번 실행하거나, 활성화 없이 `.venv\Scripts\python.exe -m pip ...` 처럼 직접 부르면 됩니다.

**2. 웹 데모 띄우기** (Windows · macOS 같음)

```bash
uvicorn app.main:app --port 8000
```

브라우저에서 <http://localhost:8000> 을 엽니다.

- **키 없이 예시 재생**: 헤더의 **예시 대화 재생 (키 없이)** 을 누르거나, 작품 고르기의 **예시 · 삼국지 방통 (읽기 전용)** 을 고릅니다. 예시 대화는 '다음' 또는 '자동 재생'으로 위 녹화와 같은 대화를 한 단계씩 볼 수 있습니다.
- **키 넣고 내 작품 만들기**: 오른쪽 위 **키 설정**에서 제공자와 키를 넣고 **새 작품**에 제목·장르·한 줄 아이디어를 씁니다. 키는 브라우저 탭(sessionStorage)에만 보관되고 서버는 저장하지 않습니다.
  - Gemini (무료 등급 있음): [Google AI Studio](https://aistudio.google.com/apikey)에서 키 발급. 무료 등급은 분당·일일 요청 한도가 있어, 한도에 걸리면 기다렸다 다시 시도합니다.
  - Claude (유료): [Anthropic Console](https://console.anthropic.com/)에서 키 발급.
- **키 없이 끝까지 눌러 보기**: 모델 대신 저장된 응답을 쓰는 목(mock) 모드로 띄우면 새 작품의 1~7단계를 끝까지 진행해 볼 수 있습니다.

```powershell
# Windows
$env:PLANNER_MOCK="1"; uvicorn app.main:app --port 8000
```

```bash
# macOS / Linux
PLANNER_MOCK=1 uvicorn app.main:app --port 8000
```

키를 화면 대신 환경변수로 넣어 둘 수도 있습니다: Windows `$env:GEMINI_API_KEY="..."; $env:PLANNER_PROVIDER="gemini"`, macOS `export GEMINI_API_KEY=... PLANNER_PROVIDER=gemini` (Claude 는 `ANTHROPIC_API_KEY`, 제공자 기본값이 claude).

**3. 명령줄(CLI): `scripts/run_pipeline.py`**

이미 쓴 자료(캐릭터 시트·메모·원고의 hwp·txt·md)가 있으면 폴더째 넣습니다. 파일 이름에 '캐릭터'가 있으면 캐릭터 시트, '화'가 있으면 원고, 나머지는 메모로 읽습니다. 웹 화면에서도 새 작품의 **기존 자료** 칸이나 보드의 **자료 올리기**로 올릴 수 있습니다(파일당 5MB).

Windows (PowerShell, 줄 잇기는 백틱 `` ` ``)

```powershell
$env:GEMINI_API_KEY="..."; $env:PLANNER_PROVIDER="gemini"; $env:PLANNER_GEMINI_THINKING="high"
# 자료만 가져오고 멈춤 → 웹의 '작품 고르기'에서 열어 1단계부터 직접 고르기
python scripts/run_pipeline.py --folder "C:\내자료" --title "가제" --genre "장르" --episodes 300 --import-only `
  --must-keep "꼭 지킬 설정 1" --must-keep "꼭 지킬 설정 2"
# 7단계 자동 실행 (단계마다 위반이 가장 적은 안을 고름). --web 이면 결과를 웹에서 열어 고칠 수 있음
python scripts/run_pipeline.py --folder "C:\내자료" --title "가제" --genre "장르" --web
# 한 줄 아이디어만으로
python scripts/run_pipeline.py --title "가제" --genre "장르" --idea "한 줄 아이디어" --web
```

macOS / Linux

```bash
export GEMINI_API_KEY=... PLANNER_PROVIDER=gemini PLANNER_GEMINI_THINKING=high
python scripts/run_pipeline.py --folder ~/내자료 --title "가제" --genre "장르" --episodes 300 --import-only \
  --must-keep "꼭 지킬 설정 1" --must-keep "꼭 지킬 설정 2"
python scripts/run_pipeline.py --folder ~/내자료 --title "가제" --genre "장르" --web
python scripts/run_pipeline.py --title "가제" --genre "장르" --idea "한 줄 아이디어" --web
```

그 밖의 옵션(`--pick 1=2` 작가 선택 지정, `--vs` 다양성 모드, 평가 스크립트)은 아래 [실행 (명령 모음)](#실행-명령-모음).

## 왜 만들었나

- 작가들은 AI가 본문을 쓰는 데 거부감이 크고, 생성된 본문은 작품의 맥락 없이 흘러갑니다.
- 반면 기획 단계(로그라인, 시놉시스, 인물 설계, 회차 구성)는 작법상 정해진 틀이 있어 **구조화된 보조**가 잘 맞습니다.
- 기획 결과를 담는 **스토리 바이블(JSON)** 은 그대로 웹툰 콘티, 드라마 각색, 캐릭터 챗봇의 원천 자료가 되는 IP 메타 정보입니다.

## 예시: 「삼국지 방통이 싸가지를 숨김」

작가가 연재를 준비하며 쓴 캐릭터 시트(hwp, 22명), 작품 메모, 0~2화 원고를 넣고 돌린 결과가 `examples/demo_project.json` 에 있습니다(아래 '한눈에 보기'의 원천). 한 줄 아이디어에서 대화로 시작하는 기록은 아래 [대화형 웹 데모](#대화형-웹-데모)에 있습니다.
- 캐릭터 시트의 작가가 쓴 칸(이름, 외모, 컨셉 한줄 등)은 규칙으로 그대로 읽어 잠그고, 비어 있는 내면 묘사·트라우마·갈등 구조만 제안합니다.
- 작가 구상(방통은 입신양명 → 위민, 제갈량은 충의 → 조조에 대한 사적 복수로 교차하는 X자 성장 곡선)을 아이디어로 넣었습니다.
- 1단계 셀링포인트는 작가가 X자 교차 안(2안)을 고른 것으로 지정했고(`--pick 1=2`), 나머지 단계는 위반이 가장 적은 안을 자동으로 골랐습니다. 자동으로만 고른 기록은 `examples/demo_auto_pick.json`, X자 안만 지정한 기록은 `examples/demo_x_pick.json` 에 있고, 세 기록의 차이는 아래 '한눈에 보기'의 D에서 비교합니다.
- 작가 필수 설정(`--must-keep`) 4개: 초반 위기(채부인·유종 밀회 목격 → 기절 → 채모가 장수-조조 전선으로 강제 복무), 전선에서 감녕과 엮임, 중반 유종(채모)·유기·유비(제갈량) 3파전 정치극, 제갈량의 유비 진입 동기는 조조에 대한 복수.

### 한눈에 보기

에이전트 흐름도, 평가 결과, 300화 구조 타임라인, 인물 관계도, X자 성장 곡선(의도 vs 실제 결과)을 한 페이지에 모았습니다. 외부 파일 없이 혼자 열리는 [`docs/overview.html`](docs/overview.html)을 내려받아 브라우저로 열면 막대·점에 마우스를 올려 근거를 볼 수 있고, 아래는 그 페이지의 주요 그림이고, 전체 한 장짜리 캡처는 [`docs/overview.png`](docs/overview.png) 입니다. 페이지는 `python scripts/build_overview.py` 로 `examples/` 결과 파일에서 다시 만들 수 있습니다.

**작품 구조**: 300화 위에 놓은 15단계 장과 5파트

![300화 구조 타임라인](docs/img/timeline.png)

**인물 관계도**: 작가 캐릭터 시트 22명 중 인물 설계에 들어간 4명과 관계

![인물 관계도](docs/img/relations.png)

**X자 성장 곡선**: 작가가 넣은 구상(점선)과 실제로 나온 15단계 장에서 읽은 방향(실선)

![X자 성장 곡선: 의도 vs 실제 결과](docs/img/xcurve.png)

## 어떻게 동작하나

![에이전트 흐름도](docs/img/flow.png)

```mermaid
flowchart LR
  subgraph 단계["기획 단계 (코드가 순서를 쥠)"]
    S0[0 기존 자료 가져오기<br/>hwp·txt·원고] --> S1[1 셀링포인트 3안] --> S2[2 로그라인·전체 줄거리 3안] --> S3[3 인물 설계<br/>주인공·반동인물 2안·관계표] --> S4[4 시놉시스] --> S5[5 5막·15단계 장] --> S6[6 파트·에피소드] --> S7[7 초반 6화 사건·장면]
  end
  subgraph 고리["단계마다 도는 고리"]
    P[제안 생성] --> C{규칙 검수<br/>코드 + LLM 판정}
    C -- 실패: 이유 붙여 재제안, 최대 2회 --> P
    C -- 통과 --> A[작가 선택·수정·잠금]
    A -- 다시 요청 --> P
  end
  A --> B[(스토리 바이블<br/>버전 기록 · 잠금)]
  B -- 읽기 --> P
```

| 구성 | 내용 | 코드 |
| --- | --- | --- |
| 단계별 출력 형식 | 단계마다 Pydantic 스키마로 구조화 출력을 강제. 어떤 형식에도 '본문' 칸이 없음 | `planner/schemas.py` |
| 작법 규칙 카드 20개 | 노션 「웹소설 스토리 구조」, 캐릭터 시트 양식, 도입부 설계 글, 웹소설 연재 관행(클리프행어·사이다)에서 뽑은 규칙. 코드 검사 12개 + LLM 판정 8개 | `planner/rules.py` |
| 검수·재제안 고리 | 만든 쪽과 검사하는 쪽을 분리. 실패한 규칙과 이유를 붙여 최대 2번 다시 제안 | `planner/agent.py` |
| Verbalized Sampling (선택) | 1·2단계에서 후보 5개를 확률(prob)과 함께 말로 뽑게 하고, 모두 검수한 뒤 규칙을 통과한 것 중 확률이 낮은 꼬리 쪽 3안을 고름. `--vs` 또는 `PLANNER_VS=1` | `planner/agent.py` |
| 스토리 바이블 (메모리) | 모든 단계가 읽고 쓰는 단일 원천. SQLite 버전 기록, 작가가 고친 칸은 잠금, 고른 안·버린 안을 취향 메모리로 기록 | `planner/bible.py` |
| 기존 자료 가져오기 | 한글(hwp) 바이너리에서 텍스트 추출 → 캐릭터 시트는 규칙으로 칸별 파싱(작가 글자 그대로), 원고·메모의 확정 설정은 LLM이 근거 구절과 함께 추출 | `planner/importer.py` |
| 수정 요청 에이전트 | "반동인물을 더 입체적으로" 같은 요청을 받아 읽기·쓰기·검사 도구로 바이블을 고침. 잠긴 칸은 도구 수준에서 거부 | `planner/editor.py` |
| 안내 에이전트 | 바이블 완성도(코드 계산)와 작가 입력을 보고 다음 할 일을 구조화 출력으로 제안. 선택지는 코드가 만든 후보 중에서만 고르고, 각 선택지는 기존 제안·확정·수정·칸 채우기 동작에 묶임 | `planner/guide.py` |
| 웹 데모 | FastAPI 백엔드 + 왼쪽 대화 / 오른쪽 기획 보드. BYOK (Claude / Gemini), 키 없이 보는 예시 대화 재생 | `app/` |

LangChain 같은 프레임워크 없이 Anthropic SDK와 google-genai SDK를 직접 호출합니다. 단계 순서, 검수, 재제안, 도구 루프가 코드에 그대로 드러나도록 했습니다.

### 작법 규칙 예시

| 번호 | 규칙 | 검사 | 출처 |
| --- | --- | --- | --- |
| LOG-1 | 로그라인에 결말이 없다 | LLM | 노션 1단계 |
| BEAT-1 | 15단계 장의 회차 범위가 목표 분량에 비례 (300화 기준 환산) | 코드 | 노션 4단계 |
| EP-2 | 에피소드 첫 두 화는 결이 아닌 지점에서, 마지막 화는 결에서 끊는다 | 코드 | 노션 9단계 |
| OPEN-1 | 1~3화에 불리한 상황 → 급변 → 위기를 기회로 → 첫 보상 | LLM | 도입부 설계 글 |
| CHR-1 | 배경의 모든 사건은 내면 묘사 중 하나의 원인이다 | 코드 | 캐릭터 시트 양식 |
| CHR-3 | 반동인물은 주인공과 양립 불가능한 항목을 가진다 (대립형·거울형 2안) | LLM | 캐릭터 시트 양식 |
| HOOK-1 | 매 화의 끊는 지점은 이름 있는 인물이 나오는 구체적 사건이다 ('긴장감 고조' 같은 막연한 끊기 금지) | 코드 | 연재 관행 |
| CONC-1 | 장·에피소드·장면 요약은 누가 누구에게 무엇을 하는지 쓴다. 막연한 요약은 20% 이하 | 코드 | 연재 관행 |
| PAY-1 | 에피소드(3화)마다 끝에 구체적 보상·사이다가 있고, 1~6화에 두 번 이상 | LLM | 연재 관행 |
| ARC-1 | 성장 곡선이 'A → B'인 인물은 앞쪽 장에 A 상태의 사건, 뒤쪽에 B로 돌아서는 계기가 있다 (처음부터 B면 실패: 충의 → 복수귀인데 첫 등장부터 복수귀) | LLM | 캐릭터 시트 양식 · 성장 곡선 |
| NO-PROSE | 대사·서술 문장을 쓰지 않는다 | 코드 | 프로젝트 원칙 |

전체 목록은 `GET /api/rules` 또는 `planner/rules.py`.

## 대화형 웹 데모

작가는 보통 작은 아이디어 하나로 시작합니다. 웹 데모는 **제목·장르·한 줄 아이디어**만 받고, 나머지는 안내 에이전트와 대화하며 채웁니다.

```bash
uvicorn app.main:app --port 8000   # http://localhost:8000
```

- **왼쪽 대화**: 안내 에이전트가 지금 상태를 설명하고 선택지 2~4개를 버튼으로 냅니다. 버튼마다 실제로 부를 동작(단계 제안 요청 / 안 확정 / 수정 에이전트 / 작가 칸 저장)이 붙어 있습니다. 물어볼 것이 있으면 질문과 답이 들어갈 바이블 경로를 함께 보여 주고, 답은 작가 칸으로 잠깁니다. 입력칸에 자유롭게 쓰면 그 말을 피드백으로 다시 제안받을지, 필수 설정으로 남길지, 수정 요청으로 보낼지 선택지로 돌려줍니다.
- **오른쪽 기획 보드**: 단계 진행·구체화 %, 셀링포인트·로그라인, 인물 카드(시트가 없는 인물은 점선 카드), 300화 타임라인(15단계 장 · 파트 · 에피소드), 파트별 에피소드 목록, 시놉시스. 동작이 끝나면 **방금 바뀐 칸이 노랗게 깜빡입니다.**
- **보드를 누르면 그곳부터**: 에피소드 카드를 누르면 그 에피소드의 기승전결(사건 4개, 화별 장면, 끊는 지점)을 같이 짜거나 고치는 선택지가 나오고, 결과는 7단계와 같은 코드 규칙(HOOK-1, CONC-1, EP-2, NO-PROSE)으로 바로 검사해 카드에 표시합니다. 장(타임라인)이나 인물 카드도 누를 수 있습니다.
- **반동인물이 먼저**: 누른 에피소드가 반동인물이 처음 움직이는 장에 있으면, 에피소드보다 그 인물의 시트(없으면 새로, 있으면 첫 등장 설계 `first_entrance`: 이 시점의 목표·압박 수단·약점)를 먼저 맨 앞에 제안합니다.
- **키 없이**: 헤더의 **예시 대화 재생**은 `examples/demo_session.json` 에 기록해 둔 방통 대화를 그대로 다시 보여 줍니다. 키가 없으면 안내도 코드만으로(완성도 계산 + 후보) 같은 형식으로 나오고, 모델을 부르는 버튼을 누를 때만 키를 물어봅니다.

**나눠 맡기.** 무엇이 비었는지(완성도), 지금 할 수 있는 일(후보와 우선순위, 예: 첫 등장 반동인물은 0순위)은 코드가 계산합니다. LLM은 그중 2~4개를 골라 설명하고 질문을 정할 뿐입니다. 후보에 없는 동작, 허용 목록 밖의 질문 경로, 대사처럼 보이는 문장이 섞인 안내는 검증에서 버리고 코드 안내로 대신합니다. 그래서 안내가 틀려도 바이블을 망가뜨릴 수 없고, 본문 생성 금지 원칙도 그대로입니다.

| API | 설명 |
| --- | --- |
| `POST /api/projects` | `{title, genre, idea}` 만으로 작품 만들기 (목표 회차 기본 300) |
| `POST /api/projects/{id}/guide` | `{user_input, focus, history}` → `{turn: {message, options[], questions[], focus, source}, completeness}`. focus 는 `episode:31-33`, `beat:3`, `character:감녕` |
| `POST /api/projects/{id}/stages/{n}/propose` · `/choose` | 선택지의 `propose` · `choose` 동작 |
| `POST /api/projects/{id}/edit` | 선택지의 `edit` 동작. 수정 뒤 작가 칸 복원, 바뀐 에피소드 기승전결 검사 |
| `PATCH /api/projects/{id}/bible` | 선택지의 `set` 동작과 질문의 답. 경로 끝 `[+]` 는 목록에 덧붙이기 (`settings.must_keep[+]`) |
| `GET /api/demo_session` | 예시 대화 기록 |

예시 대화는 `scripts/record_session.py` 가 웹과 같은 엔드포인트 함수를 그대로 불러 기록합니다. 작가 역할(입력과 고르기)은 스크립트가 미리 정한 대로 합니다.

```bash
PLANNER_PROVIDER=gemini PLANNER_GEMINI_MODEL=gemini-3.5-flash-lite PLANNER_GEMINI_THINKING=high python scripts/record_session.py
```

기록된 예시 대화(gemini-3.5-flash-lite, thinking high, 417초, 입력 178,680 / 출력 127,791 토큰)의 흐름:

1. 제목·장르·한 줄로 시작 → 안내가 꼭 넣을 설정을 물음 → 3파전 정치극과 초반 위기(밀회 목격 → 전선 강제 복무)를 답으로 넣어 필수 설정으로 잠금
2. X자 교차(방통 입신양명 → 위민, 제갈량 충의 → 복수귀)를 입력칸에 씀 → 안내가 '필수 설정으로 남기기'와 '제안 받기'를 선택지로 냄 → 저장 후 셀링포인트 3안 중 2안 확정
3. 인물 설계 전에 감녕(유쾌한 사이코·사이다 감초)과 제갈량의 유비 진입 동기를 말해 필수 설정으로 남김 → 1~7단계 확정 (모든 단계 규칙 위반 0건)
4. 보드에서 37~39화를 누름 → 안내가 에피소드보다 **반동인물 제갈량·사마의의 첫 등장 설계를 맨 앞에** 제안 → 차례로 채운 뒤 37~39화 기승전결(사건 4개, 화별 장면 2~3개, 끊는 지점)을 짬 → "끊는 지점은 감녕의 위장 배신으로"라는 요청을 반영해 다듬음 (HOOK-1 · CONC-1 · EP-2 · NO-PROSE 통과)

안내 25번은 모두 LLM 안내로 검증을 통과했습니다(코드 안내로 대신한 경우 0번). 구체화 진행률은 0% → 90%.

솔직한 한계: 작가 시트 없이 한 줄에서 시작해 제갈량 컨셉 한줄이 잠기지 않았는데도, 15단계 장에서 제갈량은 '주제 명시' 장 한 곳(충의·복수 섞임)을 빼면 처음부터 복수 쪽으로만 나옵니다(이름이 나오는 7개 장 중 충의 0, 복수 5). 모델이 '흑화'를 앞당겨 쓰는 경향이 있고, 그래서 성장 곡선의 앞 상태(A)가 장에 실제로 나오는지 보는 ARC-1 규칙을 넣었고, 이 규칙은 방통 바이블의 제갈량을 매번 실패로 잡습니다(아래 결함 주입 평가 참고).

### 공개 데모 (허깅페이스 Space, BYOK)

**공개 데모: [https://huggingface.co/spaces/Iremos/webnovel-planner](https://huggingface.co/spaces/Iremos/webnovel-planner)** (Gradio SDK + ZeroGPU 하드웨어)

설치 없이 브라우저에서 쓰는 공개 데모는 허깅페이스 Space(Gradio SDK + ZeroGPU 하드웨어, 포트 7860)로 올립니다. 공개 모드(`PLANNER_PUBLIC=1`)에서는:

- **키**: 서버 환경변수의 키를 쓰지 않습니다. 모델을 부르는 요청은 방문자가 '키 설정'에 넣은 키(`X-LLM-Key`)로만 처리하고, 키는 DB·로그에 남기지 않습니다. 모델 오류 메시지에 키가 섞여 오면 가리고, 예상 못 한 오류는 응답에 일반 문구만 보냅니다. 접근 로그는 끕니다. (`tests/test_public.py` 가 로그·에러 응답·DB 파일에 키가 없는지 확인)
- **방문자 격리**: 브라우저 탭마다 만든 세션 ID(sessionStorage, `X-Session` 헤더)로 작품을 나눕니다. 다른 세션의 작품은 목록에 없고, 주소를 알아도 읽기·쓰기 모두 404입니다. 예시 작품과 예시 대화는 파일에서 읽기만 하므로 모두에게 읽기 전용으로 보입니다.
- **저장**: DB 는 임시 경로(`PLANNER_DB`, 기본 `/tmp/webnovel-planner/planner.db`)에 두고, 마지막 요청 뒤 `PLANNER_SESSION_TTL_H`(기본 24)시간이 지난 세션의 작품은 지웁니다.
- **자료 올리기**: 화면의 '자료 올리기'(또는 새 작품 화면의 '기존 자료')로 hwp·txt·md 를 파일당 5MB까지 올리면 `POST /api/projects/{id}/import` 가 명령줄 `--folder` 와 같은 방식으로 가져옵니다.

로컬에서 Space 와 같은 공개 모드로 띄우기. Space 폴더에서는 `python app.py`(Gradio 포함, 아래), 저장소에서는 Gradio 없이 FastAPI 만:

```powershell
# Windows
$env:PLANNER_PUBLIC="1"; $env:PORT="7860"; python -m app      # http://localhost:7860
```

```bash
# macOS / Linux
PLANNER_PUBLIC=1 PORT=7860 python -m app
```

Space 에 올리기. 허깅페이스에서 Static 만 무료이고 Gradio·Docker SDK 는 유료 플랜이 필요하지만, **ZeroGPU 하드웨어를 고른 Gradio Space 는 무료 개인 계정도 2개까지 올릴 수 있습니다**(이메일 인증, 가입 30일 이상). 그래서 기본은 Gradio SDK 입니다. 이 앱은 GPU 를 쓰지 않으므로 ZeroGPU 할당량도 쓰지 않습니다. Space 루트의 `app.py`(원본: `deploy/hf-space/app.py`)가 기존 FastAPI 앱을 `gr.mount_gradio_app` 으로 감싸 7860 포트로 띄웁니다. Space 는 `GRADIO_SSR_MODE=True` 를 주는데, 그대로 두면 Gradio 의 Node SSR 서버가 7860 을 먼저 잡아 포트가 겹치므로 `app.py` 에서 SSR 을 끕니다. 기존 웹 화면은 `/` 그대로, Gradio 화면은 `/gradio` 에 간단한 안내만 있습니다. ZeroGPU 용 `@spaces.GPU` 빈 함수가 하나 있지만 부르지 않습니다. 루트 `app.py` 와 이름이 겹치지 않도록 저장소의 `app/` 패키지는 Space 에서 `webapp/` 으로 들어갑니다.

```bash
python scripts/make_space.py     # 저장소 옆 webnovel-planner-space/ 에 Space 용 파일만 복사 (requirements 에 gradio·spaces 추가)
cd ../webnovel-planner-space && python app.py     # 로컬 확인: http://localhost:7860 (/gradio 는 안내)
```

1. huggingface.co 에서 **New Space** → SDK **Gradio** (Blank) → 하드웨어 **ZeroGPU** → Public. Secrets 에는 아무 키도 넣지 않습니다. (이 저장소의 Space: `Iremos/webnovel-planner`)
2. Space 저장소를 `webnovel-planner-space/` 로 clone 한 뒤 `make_space.py` 를 다시 실행하면 `.git` 은 두고 파일만 새로 채웁니다. 그 폴더에서 commit · push 합니다(비밀번호 자리에 쓰기 권한 액세스 토큰). 웹의 Files → Upload files 로 끌어다 놓거나, `hf auth login` 뒤 `hf upload Iremos/webnovel-planner ../webnovel-planner-space . --repo-type space` 로 올려도 됩니다.

재생 데모(Static Space, 무료)는 서버 없이 열리는 정적 페이지입니다. 같은 웹 화면에 `window.STATIC_DEMO` 를 켜서 예시 대화 재생과 예시 작품 보드만 남기고, 데이터는 `data/*.json` 으로 같이 넣습니다(예시 작품의 완성도는 미리 계산). 키 입력·새 작품·자료 올리기 대신 'GitHub 에서 받아 로컬 실행' 안내와 저장소 링크가 나옵니다.

```bash
python scripts/make_static_demo.py   # 저장소 옆 webnovel-planner-demo/ 에 index.html·app.js·style.css·data/ ·README(sdk: static)
hf upload Iremos/webnovel-planner-demo ../webnovel-planner-demo . --repo-type space
```

## 평가

### 검수가 모순을 잡는가: 결함 주입 (Finding Flawed Fictions 방식)

`scripts/inject_flaws.py` 는 방통 바이블(`examples/demo_project.json`)에 모순을 하나씩 넣은 변형 15개와, 손대지 않은 대조본을 만듭니다. 유형은 5가지이고 유형마다 3개입니다: 인물 나이, 인물 관계, 사건의 회차 순서, 잠긴 설정 위반, 죽은 인물의 재등장. 변형마다 그 모순이 들어간 단계(3~7단계)의 기존 검수(코드 규칙과 LLM 판정 규칙 전부)를 돌립니다. 판정 모델은 gemini-3.5-flash-lite(생각 수준 high)이고, 대조본은 LLM 판정이 매번 다를 수 있어 3번 돌렸습니다. "위치까지 맞힘"은 실패 사유에 그 모순의 핵심어(인물 이름, 회차 등)가 들어 있는 경우입니다.

| 탐지 기준 | 탐지율 (변형 15개) | 위치까지 맞힘 | 오탐률 (대조본) |
| --- | --- | --- | --- |
| 전체 규칙 경보 | 15/15 (100%) | 8/15 | 3/3 |
| CONS-1만 | 6/15 (40%) | 6/15 | 0/3 |
| 대조본에 없던 경보 | **8/15 (53%)** | 8/15 | **0/3** |

| 유형 | 전체 규칙 경보 | CONS-1만 | 대조본에 없던 경보 | 잡은 규칙 |
| --- | --- | --- | --- | --- |
| 나이 | 3/3 (위치 0) | 0/3 | 0/3 | ARC-1 |
| 관계 | 3/3 (위치 0) | 0/3 | 0/3 | ARC-1 |
| 회차 순서 | 3/3 (위치 3) | 2/3 (위치 2) | 3/3 (위치 3) | BEAT-1, CONS-1 |
| 잠긴 설정 위반 | 3/3 (위치 3) | 2/3 (위치 2) | 3/3 (위치 3) | LOCK-1, CONS-1 |
| 죽은 인물 재등장 | 3/3 (위치 2) | 2/3 (위치 2) | 2/3 (위치 2) | CONS-1 |

- "전체 규칙 경보" 100%는 의미가 없습니다. 새 ARC-1 규칙이 대조본에서도 3번 모두 실패를 냈기 때문입니다. 방통 바이블의 제갈량은 실제로 첫 등장부터 복수귀로 나오므로(위 '솔직한 한계'), 이 경보는 오탐이 아니라 진짜 결함을 꾸준히 잡은 것입니다. 그래서 실제 지표는 "대조본에 없던 경보"(대조본에서 한 번도 울리지 않은 규칙의 경보만 셈)로 봅니다: **8/15 탐지, 오탐 0/3**.
- 잘 잡는 것: 회차 순서(코드 규칙 BEAT-1이 회차를 직접 비교)와 잠긴 설정 위반(코드 규칙 LOCK-1이 작가 값과 직접 비교)은 3/3입니다. 죽은 인물 재등장은 CONS-1(LLM)이 2/3을 잡았고, 유표가 중간에 죽는 변형(DEAD-3)은 놓쳤습니다.
- 못 잡는 것: 인물 나이와 관계 모순은 0/3입니다. CONS-1은 "앞 단계와 모순되지 않는다"를 LLM에게 묻는 규칙인데, 인물 시트의 나이·관계 칸까지 대조하지 못했습니다. 이 두 유형은 LLM 판정보다 코드 대조(인물 시트의 나이·관계 칸과 장 요약을 비교)가 맞는 자리입니다.
![결함 주입 평가: 유형별 탐지](docs/img/flaws.png)

- 코드 규칙만 돌리면(`--code-only`) 2/15(BEAT-1, LOCK-1)를 잡고 오탐은 0/1입니다. 결과 전체는 `examples/eval_flaws.json` 에 있습니다.

### 다양성: Verbalized Sampling (1·2단계)

`--vs`(또는 `PLANNER_VS=1`)를 켜면 1단계(셀링포인트)와 2단계(로그라인)에서 모델이 후보 5개와 각 후보의 확률(prob)을 말로 내놓습니다. 5개를 모두 검수한 뒤, 규칙을 통과한 후보 가운데 확률이 낮은 꼬리 쪽 3개를 작가에게 보여 줍니다. 가상 아이디어 4개를 기존 방식과 VS 방식으로 각각 돌리고, 세 안끼리의 평균 코사인 유사도를 gemini-embedding-001(SEMANTIC_SIMILARITY)로 쟀습니다.

| 단계 | 방식 | 세 안 평균 코사인 유사도 (낮을수록 다양) | 규칙 통과 (검사) | 치명 위반 없는 안 | 첫 제안 통과 | 재제안 |
| --- | --- | --- | --- | --- | --- | --- |
| 1단계 셀링포인트 | 기존 (3안) | 0.862 | 12/12 | 12/12 | 12/12 | 0회 |
| 1단계 셀링포인트 | VS (5후보 → 꼬리 3안) | **0.825** | 12/12 | 12/12 | 12/12 | 0회 |
| 2단계 로그라인·전체 줄거리 | 기존 (3안) | 0.930 | 36/36 | 12/12 | 36/36 | 0회 |
| 2단계 로그라인·전체 줄거리 | VS (5후보 → 꼬리 3안) | **0.895** | 36/36 | 12/12 | 36/36 | 0회 |

![Verbalized Sampling: 아이디어별 세 안 유사도](docs/img/vs.png)

- 아이디어 4개 모두, 두 단계 모두에서 VS 쪽 유사도가 낮았습니다(8쌍 중 8쌍). 규칙 통과율은 두 방식 모두 100%라 다양성을 얻으면서 규칙 준수는 잃지 않았습니다.
- 꼬리를 고른 효과: 같은 5후보에서 확률이 높은 3개를 골랐다면 유사도는 1단계 0.861, 2단계 0.916이었습니다. "5개를 내라"만으로는 기존 방식과 거의 같고, 낮은 확률 쪽을 고른 것이 차이의 대부분을 만듭니다.
- 한계: 1단계에 걸리는 규칙은 NO-PROSE 하나뿐이고 5후보가 전부 통과해서, 이 표의 통과율은 두 방식을 가르지 못합니다. 아이디어 4개 × 1회라 표본이 작습니다. 결과 전체(후보, 확률, 검수 결과)는 `examples/eval_vs.json` 에 있습니다.

### 방통 작품 (gemini-3.5-flash-lite, 생각 수준 비교)

아래 두 표의 minimal·low·high 줄과 가상 아이디어 4개는 HOOK-1·CONC-1·PAY-1 을 넣기 전(규칙 16개, 검사 34개)에 잰 값입니다.
| 생각 수준 | 첫 제안 위반 | 최종 위반 | 재제안 | 시간 | 입력/출력 토큰 |
| --- | --- | --- | --- | --- | --- |
| minimal | 4 / 34 | 1 / 34 | 3회 | 95초 | 268,547 / 28,069 |
| low | 2 / 34 | 1 / 34 | 1회 | 68초 | 135,033 / 18,014 |
| high | 2 / 34 | 0 / 34 | 1회 | 187초 | 140,865 / 67,485 |
| high (최종 예시, 규칙 19개) | 2 / 40 | 1 / 40 | 1회 | 188초 | 205,488 / 62,687 |

"최종 예시"는 `examples/demo_project.json` 을 만든 실행으로, 기존 자료 가져오기(하이브리드 파싱)와 X자 성장 곡선 아이디어가 함께 들어갔고 1단계는 작가 지정(2안)입니다. 작가 필수 설정(must_keep) 4개와 새 규칙 3개(HOOK-1·CONC-1·PAY-1)가 들어갔고, 검사 수가 40개로 늘었습니다. 1단계는 이전 기록의 제안 3개를 재사용해 그 단계의 시간·토큰은 들지 않았습니다. 남은 위반 1건은 인물 설계의 LOCK-1(작가가 쓴 방통·제갈량의 나이·외모·성격·컨셉 한줄 칸을 모델이 바꿈)이며, 코드가 작가 값으로 자동 복원했습니다.

![평가 결과: 단계별 위반과 생각 수준 비교](docs/img/eval.png)

### 가상 아이디어 4개 (high)
| 작품 | 첫 제안 위반 / 검사 수 | 최종 위반 / 검사 수 | 재제안 | 본문 생성 위반(NO-PROSE) |
| --- | --- | --- | --- | --- |
| 회귀한 편집자 | 4 / 34 | 0 / 34 | 4회 | 0 |
| 폐관 직전 무관의 막내 | 2 / 34 | 0 / 34 | 3회 | 0 |
| 악녀의 계약서 | 2 / 34 | 0 / 34 | 2회 | 0 |
| 던전 소방관 | 1 / 34 | 0 / 34 | 1회 | 0 |
| **합계** | **9 / 136** | **0 / 136** | **10회** | **0** |

가상 아이디어 4개에서 검수·재제안 고리는 첫 제안의 규칙 위반 9건(136개 검사 중)을 0건으로 줄였고, 본문 문장을 쓴 NO-PROSE 위반은 한 건도 없었습니다. 방통 작품에서 생각 수준을 minimal에서 high로 올리면 첫 제안 위반이 4건에서 2건으로, 최종 위반이 1건에서 0건으로 줄었지만, 시간은 95초에서 187초로, 출력 토큰은 28,069개에서 67,485개로 늘었습니다.

## 실행 (명령 모음)

```bash
pip install -r requirements.txt
python -m pytest -q tests

# 웹 데모 (http://localhost:8000). 키는 화면의 '키 설정'에서 넣거나 환경변수로
uvicorn app.main:app --port 8000

# 전체 단계 자동 실행 (자료 폴더 → 예시 결과 기록)
PLANNER_PROVIDER=gemini PLANNER_GEMINI_MODEL=gemini-3.5-flash-lite PLANNER_GEMINI_THINKING=high \
python scripts/run_pipeline.py --folder "자료폴더" --title "가제" --genre "장르" --episodes 300 --record

# 작가 선택 지정 (1단계는 2안). 이전 기록의 1단계 제안을 그대로 다시 쓰려면 --reuse-from 을 함께
python scripts/run_pipeline.py --folder "자료폴더" ... --record --pick 1=2 \
  --reuse-from examples/demo_x_pick.json --reuse-stages 1 \
  --must-keep "초반 위기: …" --must-keep "…"

# 한눈에 보기 페이지 다시 만들기 (docs/overview.html, 절별 그림은 docs/img/)
python scripts/build_overview.py

# 데모 녹화 다시 만들기 (docs/demo.mp4, docs/demo.gif): Playwright + 설치된 Edge + ffmpeg
npm i playwright-core && node scripts/record_demo_video.js   # uvicorn 이 8000 포트에서 떠 있어야 함

# 평가 (가상 아이디어 4개)
python scripts/run_pipeline.py --ideas examples/ideas.json --out examples/eval_ideas.json

# Verbalized Sampling 켜고 돌리기 (1·2단계)
python scripts/run_pipeline.py --ideas examples/ideas.json --vs
# VS 평가: 아이디어 4개 × 기존/VS, 세 안의 임베딩 유사도와 규칙 통과율 (examples/eval_vs.json)
python scripts/eval_vs.py
# 결함 주입 평가: 모순 15개 변형 + 대조본 (examples/eval_flaws.json). --code-only 는 키 없이 코드 규칙만
python scripts/inject_flaws.py
```

| 환경변수 | 기본값 | 설명 |
| --- | --- | --- |
| `PLANNER_PROVIDER` | `claude` | `claude` 또는 `gemini` |
| `PLANNER_MODEL` | `claude-opus-5-5` | Claude 모델 |
| `PLANNER_GEMINI_MODEL` | `gemini-3.5-flash-lite` | Gemini 모델 |
| `PLANNER_GEMINI_THINKING` | (모델 기본) | `minimal` / `low` / `medium` / `high` |
| `PLANNER_MOCK` | | `1` 이면 저장된 응답으로 API 없이 실행 |
| `PLANNER_VS` | | `1` 이면 1·2단계에 Verbalized Sampling |
| `PLANNER_EMBED_MODEL` | `gemini-embedding-001` | VS 평가의 임베딩 모델 |

### BYOK와 키 보관

웹 화면에서 넣은 키는 브라우저 탭(sessionStorage)에만 보관되고, 요청 헤더로 서버에 전달되어 그 요청 동안만 쓰입니다. 서버는 키를 저장하거나 로그에 남기지 않습니다. 걱정된다면 저장소를 받아 로컬에서 실행하세요.

## 참고 자료

- 쪼꼬, 「웹소설 스토리 구조」 (노션) — 10단계 구조, 1세부파트 = 2에피소드 = 4사건 = 6화 = 16장면
- 블레이크 스나이더, 『SAVE THE CAT』 — 15단계 장
- nothingcat, 「도입부 설계」, 「캐릭터 시트 작성법」 (티스토리)
- 캐릭터 시트 양식 (한글 문서)
- Zhang et al., Verbalized Sampling: How to Mitigate Mode Collapse and Unlock LLM Diversity (arXiv 2510.01171) — 1·2단계 후보 다양화
- Ahuja et al., Finding Flawed Fictions: Evaluating Complex Reasoning in Language Models via Plot Hole Detection (arXiv 2504.11900) — 결함 주입 평가
