<div align="center">
  <img src="docs/assets/logo.svg" alt="LeanPilot" width="620">
  <p><strong>Lean 4 형식 증명을 위한 자체 개발 터미널 AI 에이전트.</strong><br>
  기존 코딩 에이전트 프레임워크나 확장팩 없이 처음부터 직접 작성. <strong>런타임 서드파티 의존성 0</strong> (Python 표준 라이브러리만 사용).</p>
  <p>
    <a href="README.md">English</a> ·
    <a href="README.zh-CN.md">简体中文</a> ·
    <a href="README.ja.md">日本語</a> ·
    <a href="README.ko.md">한국어</a>
  </p>
  <p>
    <img src="https://img.shields.io/badge/version-v0.8.0-2f81f7?style=flat-square" alt="version">
    <img src="https://img.shields.io/badge/python-3.10%2B-3776ab?style=flat-square&logo=python&logoColor=white" alt="python">
    <img src="https://img.shields.io/badge/runtime%20dependencies-0-3fb950?style=flat-square" alt="dependencies">
    <img src="https://img.shields.io/badge/tools-16-8957e5?style=flat-square" alt="tools">
    <img src="https://img.shields.io/badge/tests-129%20passed-3fb950?style=flat-square" alt="tests">
    <img src="https://img.shields.io/badge/license-MIT-f0b429?style=flat-square" alt="license">
  </p>
</div>

---

**LeanPilot** 은 Lean 4 프로젝트를 일반 코드처럼 다루는 터미널 기반 AI 에이전트입니다. 자연어로 목표를 설명하면 파일을 읽고, 로컬 소스와 웹을 검색하고, 증명 목표를 확인하고, tactic을 안전하게 시험 실행하고, 증명을 수정하고, `lake build`를 실행한 뒤 마지막으로 독립 검증 게이트를 통과시킵니다. OpenAI 호환 API와 Anthropic API를 모두 지원하며(주로 DeepSeek으로 실측), Linux·macOS·Windows PowerShell에서 동작합니다. 런타임 로직 전체가 Python 표준 라이브러리 안에 있습니다 — **도구 16개, 의존성 0개**.

## 주요 특징

- **완전 자체 개발**: 에이전트 루프, LLM 클라이언트, 터미널 UI, Lean LSP 클라이언트, 논문 파서를 모두 직접 작성.
- **증명 인식 도구 체계**: 목표 조회, tactic 단계 시험, 의미 기반 정리 검색, 블루프린트 스케줄링, 공리 검사 검증 게이트.
- **연구 친화적**: arXiv / Semantic Scholar 검색, LaTeX 소스에서 정리 추출, Mathlib 후보 선언 매칭.
- **비용 예측 가능**: 매 턴마다 토큰 사용량 출력, 동일 도구 호출 3회 연속 차단, 긴 히스토리 자동 압축.
- **쾌적한 사용성**: 둥근 배너, 사고 중 스피너, ✓ / ✗ 결과 아이콘, Enter 승인, Tab 자동완성, 히스토리, `--setup` 마법사.

## 실제 화면

아래 스크린샷은 모두 **실제 터미널 세션**을 pty로 녹화한 뒤 [`scripts/ansi_to_svg.py`](scripts/ansi_to_svg.py)로 SVG로 렌더링한 것입니다. 데모는 작은 `showcase` Lean 프로젝트이며 모델은 DeepSeek `deepseek-flash`입니다.

### 1. 초기 설정 — `leanpilot --setup`

다섯 개 질문에 답하면 `~/.leanpilot/config.json`을 권한 `600`으로 저장합니다. API 키는 입력 중에도 보이지 않습니다.

<img src="docs/screenshots/01-setup.svg" alt="leanpilot 설정 마법사" width="777">

### 2. 시작 — 배너, `/help`, `/status`

배너에 모델·프로바이더·마스킹된 키·작업 디렉터리·도구 수가 표시됩니다. `/status`는 누적 토큰과 블루프린트 진행률을 보여 줍니다.

<img src="docs/screenshots/02-startup.svg" alt="leanpilot 시작 배너, /help, /status" width="912">

### 3. 자연어 지시 — 확인, 시험, 수정, 검사

> "Basic.lean의 Showcase.mul_one에 있는 sorry를 완전한 증명으로 채워라: 먼저 lean_goal로 목표를 보고, lean_step으로 시험 실행한 뒤 edit, lean_check, 마지막으로 블루프린트를 갱신하고 lean_verify를 실행하라."

에이전트는 블루프린트를 확인하고 파일을 읽은 뒤 목표 `⊢ n * 1 = n`을 얻었습니다. `lean_step`으로 `induction n with | zero => rfl | succ k ih => rw [Nat.succ_mul, ih]`를 시험 실행했고(남은 목표 없음, 경고 없음), `edit`로 파일에 기록한 뒤 `lean_check`로 컴파일에 성공했습니다.

<img src="docs/screenshots/03-proof-flow.svg" alt="leanpilot 증명 흐름: blueprint, read, lean_goal, lean_step, edit, lean_check" width="984">

### 4. 독립 검증 게이트 — 단일 정리와 프로젝트 전체

`lean_verify`는 네 가지를 검사합니다: `sorry` 없음, 사용자 정의 `axiom` 없음, `#print axioms`가 `propext` / `Classical.choice` / `Quot.sound`만 사용, 정리 문장이 블루프린트와 문자 그대로 일치. 단일 정리가 통과하면 블루프린트 노드를 `proved`로 바꾸고, 블루프린트만 넘겨 `lean_verify`를 호출하면 proved 노드를 파일별로 다시 검증해 요약합니다.

<img src="docs/screenshots/04-verify.svg" alt="leanpilot lean_verify 단일 정리와 프로젝트 검증" width="984">

## 빠른 시작

**환경 요구 사항:** Python ≥ 3.10. Lean 도구를 쓰려면 Lean 4가 필요합니다 — [elan](https://github.com/leanprover/elan)으로 설치하고 `lean` / `lake`가 `PATH` 또는 `~/.elan/bin`에 있도록 하세요.

```bash
git clone https://github.com/lizhengyang-byte/leanpilot.git
cd leanpilot
pip install .
```

설치 없이 실행:

```bash
python3 -m leanpilot --version
```

설정 및 시작:

```bash
leanpilot --setup        # 대화형 설정 → ~/.leanpilot/config.json
cd /path/to/lean-project
leanpilot                # 대화형 세션
```

단발 실행:

```bash
leanpilot -p "Proofs.lean을 읽고 Demo.mul_one의 sorry를 채운 뒤 검증하라"
```

전체 옵션은 `leanpilot --help`를 참고하세요.

## 설정

우선순위: 명령줄 인자 > 환경 변수 > `~/.leanpilot/config.json`.

| 환경 변수 | 용도 |
|---|---|
| `LEANPILOT_PROVIDER` | `openai`(OpenAI 호환, 기본) 또는 `anthropic` |
| `LEANPILOT_API_KEY` | 공통 API 키 |
| `LEANPILOT_BASE_URL` | API 기본 주소 |
| `LEANPILOT_MODEL` | 모델 이름 |
| `ANTHROPIC_API_KEY` / `DEEPSEEK_API_KEY` / `OPENAI_API_KEY` | 벤더별 자동 감지 |
| `TAVILY_API_KEY` / `BRAVE_SEARCH_API_KEY` | 선택. 웹 검색 품질 향상(없으면 키 없는 폴백 사용) |
| `LEANPILOT_MATHLIB_PATH` | 로컬 `lean_search`용 추가 Mathlib 루트 |
| `LEANPILOT_ARXIV_API_URL` / `LEANPILOT_S2_URL` / `LEANPILOT_ARXIV_EPRINT_URL` | 논문 API 주소 덮어쓰기 |
| `LEANPILOT_LEANSEARCH_URL` / `LEANPILOT_LOOGLE_URL` | 정리 검색 주소 덮어쓰기 |
| `SEMANTIC_SCHOLAR_API_KEY` | 선택. Semantic Scholar 속도 제한 완화 |
| `NO_COLOR` | 색상과 애니메이션 비활성화 |

`~/.leanpilot/config.json` 예시(`--setup` 생성, 권한 `600`):

```json
{
  "provider": "openai",
  "api_key": "sk-...",
  "base_url": "https://api.deepseek.com/v1",
  "model": "deepseek-chat",
  "max_steps": 30,
  "timeout": 300
}
```

PowerShell / bash:

```powershell
$env:DEEPSEEK_API_KEY = "sk-..."
$env:LEANPILOT_MODEL   = "deepseek-chat"
```

```bash
export DEEPSEEK_API_KEY="sk-..."
```

`--setup`에는 DeepSeek / OpenAI / Anthropic 프리셋이 있습니다. 키는 출력되거나 저장소에 기록되지 않습니다(배너에는 `sk-***2e13`처럼 마스킹).

## 사용법

| 옵션 | 설명 |
|---|---|
| `-p, --print TASK` | 단발 실행 후 종료(확인 프롬프트 없음) |
| `-y, --yes` | 대화형 모드에서 도구별 확인 생략 |
| `--setup` | 대화형 설정 마법사 |
| `--model` / `--base-url` / `--api-key` / `--provider` | 설정 임시 덮어쓰기 |
| `--max-steps N` | 작업당 최대 모델 호출 횟수(기본 30) |
| `--max-tokens N` | 응답당 최대 토큰 수 |
| `--version` | 버전 출력 |

세션 명령: `/clear`(컨텍스트와 사용량 초기화), `/status`(모델·사용량·블루프린트 진행률), `/help`, `/exit`(또는 `Ctrl-D`). `/` 입력 후 `Tab` 자동완성, 화살표 키로 히스토리(`~/.leanpilot/history`). 긴 작업은 줄 끝에 `\`를 붙여 다음 줄로 이어 쓸 수 있습니다. 변경 도구 확인 시 `Enter` 또는 `y` 허용, `n` 거부, `a` 세션 전체 허용.

Windows에서는 `bash` 도구가 자동으로 `powershell -Command`로 전환됩니다.

## 내장 도구 16개

| 도구 | 기능 | 요점 |
|---|---|---|
| `read` | 텍스트 파일 읽기 | 줄 번호, `offset` / `limit` 페이징, 디렉터리면 목록 출력 |
| `write` | 새 파일 생성·전체 덮어쓰기 | 부모 디렉터리 자동 생성 |
| `edit` | 정확한 문자열 치환 | `old_string`은 기본적으로 유일하게 일치해야 함, `replace_all=true`로 전체 치환 |
| `bash` | 셸 명령 실행 | 출력과 종료 코드 통합, 기본 타임아웃 120초(최대 600초), 긴 출력은 앞뒤 유지 |
| `web_search` | 웹 검색 | 제목 / URL / 요약, 기본 5건. Tavily → Brave → DuckDuckGo → Bing 순 폴백 |
| `web_fetch` | 웹 페이지 본문 가져오기 | 스크립트·스타일 제거 후 본문 텍스트 추출(기본 2만 자) |
| `lean_build` | `lake build [targets]` | 오류 / 경고 구조화, `defaultTargets` 미설정 시 가짜 성공 감지, 기본 600초(최대 1800초) |
| `lean_check` | 단일 Lean 파일 검사 | `lake env lean <file>` 또는 `lean <file>`, 오류·경고 목록 |
| `lean_diagnostics` | LSP 실시간 진단 | 오류 / 경고 / 정보, 1 기반 행·열 |
| `lean_goal` | 지정 위치의 증명 목표 | 1 기반 행·열, `case … ⊢ …` 반환, 목표가 없으면 명시 |
| `lean_step` | tactic 한 줄 시험 실행 | `mode=insert`(기본, 들여쓰기 계승, `by` 뒤는 +2) 또는 `mode=replace`(`sorry` / `skip` 치환). 남은 목표와 새 진단 반환, 파일은 쓰지 않음 |
| `lean_search` | 정리 검색 | `source=auto`(로컬 → 온라인) / `local` / `leansearch` / `loogle`. 이름·타입·모듈·문서·로컬 위치, 폴백 이유 보고 |
| `paper_search` | 논문 검색 | `source=auto`(arXiv → Semantic Scholar) / `arxiv` / `s2`. 제목·저자·연도·링크·초록 |
| `paper_theorems` | 논문 정리 목록 | arXiv id / URL / 로컬 `.tex`, theorem / lemma / definition 환경 파싱(제목·label·줄·문장). `match_mathlib=true`로 앞 6개에 Mathlib 후보 제시, `save_tex`로 병합 소스 저장. LaTeX 소스만 지원, PDF만 있으면 오류 |
| `blueprint` | 지속성 증명 블루프린트 | `action=init / add / update / status / next / show / graph`. 노드는 `id`·`statement`·`lean_name`·`file`·`deps`·`status`(`pending` / `proved` / `failed` / `blocked`)·`notes`. 기본 파일 `leanpilot_blueprint.json`. `next`는 의존성이 모두 proved인 노드만 반환, 순환·미지 의존성·중복 id 거부 |
| `lean_verify` | 독립 검증 게이트 | ① `sorry` 없음(`names` 지정 시 `sorryAx` 비의존); ② 사용자 정의 `axiom` 없음; ③ `#print axioms`가 `propext` / `Classical.choice` / `Quot.sound`만; ④ 문장을 블루프린트와 문자 그대로 비교(공백만 접기); ⑤ `blueprint`만 주면 proved 노드를 파일별로 검증·요약(프로젝트 검증). 실패 이유를 모두 나열 |

**Lean 도구 참고.** LSP 세션은 프로젝트 루트 단위로 재사용하며 파일 해시로 재동기화 여부를 판단합니다. 요청 타임아웃 시 프로세스를 닫고 다음 호출에서 재시작합니다. Mathlib 같은 대형 프로젝트는 의존성 캐시를 먼저 `lean_build`나 `lake exe cache get`으로 준비하세요. `lean_build` / `lean_check`는 타임아웃 시 자식 프로세스까지 종료합니다.

**검색 참고.** 로컬 `lean_search`는 현재 디렉터리(및 `LEANPILOT_MATHLIB_PATH` 또는 `.lake/packages/mathlib/Mathlib`)의 `.lean` 선언을 6초 예산으로 스캔하며 `.lake` / `.git`을 건너뜁니다. LeanSearch는 `POST https://leansearch.net/search`, Loogle은 `GET https://loogle.lean-lang.org/json?query=...`. 서비스 장애 시 단계적으로 폴백하고 이유를 보고합니다.

**블루프린트·검증 참고.** 블루프린트는 일반 JSON이라 열람·diff·버전 관리가 가능하며 재개 시 유일한 진행 근거입니다. 흐름은 계획(`init` / `add`) → 증명(`next`) → 수정(`lean_check` / `lean_diagnostics`) → 검수(`lean_verify` 통과 후 `update status=proved`)입니다. `lean_verify`는 임시 사본(`__leanpilot_verify_<file>.lean`, `#print axioms` 추가)을 만들어 검사 후 삭제하며 소스 파일은 수정하지 않습니다. `namespace`를 추적해 정규화된 이름을 만듭니다.

## 설계와 구조

- **에이전트 루프**: 모델 호출 → 도구 실행 → 결과 피드백을 최종 답변 또는 `--max-steps`까지 반복. 요청 전마다 `thinking` 이벤트를 보내 CLI가 스피너를 표시.
- **컨텍스트 보호**: 도구 결과 강제 절단, 히스토리가 길어지면 가장 오래된 긴 도구 출력 자동 압축, 동일 도구 호출 3회 연속 차단.
- **내결함성**: 429 / 500 / 502 / 503 / 504 / 529를 최대 3회 재시도, `Retry-After` 최대 10초 준수.
- **터미널 UI**: truecolor / 256색 팔레트, `NO_COLOR`와 `TERM=dumb`에서 일반 텍스트로 폴백, 비 UTF-8 터미널은 ASCII 아이콘으로 폴백, readline 자동완성과 세션 간 히스토리.

```
leanpilot/
├── leanpilot/
│   ├── cli.py         CLI 진입점: 대화 루프, 단발 모드, 설정 마법사, 여러 줄 이어쓰기
│   ├── config.py      설정 로드, 벤더 프리셋과 자동 감지
│   ├── llm.py         OpenAI 호환 / Anthropic 클라이언트, 메시지 변환, 재시도
│   ├── agent.py       에이전트 루프, 히스토리 압축, 루프 가드
│   ├── prompt.py      시스템 프롬프트
│   ├── ui.py          색상, 아이콘, 배너, 스피너, 확인 프롬프트
│   ├── lean_lsp.py    Lean 4 LSP 최소 클라이언트(표준 라이브러리만)
│   └── tools/
│       ├── __init__.py    도구 레지스트리와 확인 게이트
│       ├── fs.py          read / write / edit
│       ├── bash.py        bash / PowerShell
│       ├── web.py         web_search / web_fetch
│       ├── lean.py        lean_build / lean_check / lean_diagnostics / lean_goal / lean_step
│       ├── lean_search.py lean_search(local / LeanSearch / Loogle)
│       ├── papers.py      paper_search / paper_theorems
│       ├── blueprint.py   blueprint
│       └── verify.py      lean_verify
├── tests/            129개 테스트(온라인 4개는 기본 스킵)
├── scripts/          ansi_to_svg.py — 실제 pty 녹화를 README 스크린샷 SVG로 변환
├── docs/             ROADMAP.md, screenshots/, assets/
├── CHANGELOG.md
└── pyproject.toml
```

## 테스트

```bash
python -m unittest discover -s tests -v
```

총 129개: 각 도구 단위 테스트, 로컬 가짜 OpenAI 호환 서버를 띄워 자식 프로세스로 "모델 → 도구 호출 → 결과 → 최종 답변" 전체 경로를 도는 CLI 종단 간 테스트(실제 키 불필요), 실제 Lean 통합 테스트(`lean` / `lake` 필요), 기본 스킵되는 온라인 테스트 4개(`LEANPILOT_ONLINE_TESTS=1`로 활성화).

## 로드맵

- **v0.1** 코어: 도구 6개, 이중 API, 대화 / 단발 모드, 토큰 사용량 표시.
- **v0.2** Lean 계층: 빌드, 단일 파일 검사, LSP 진단, 목표 조회, 단계 시험.
- **v0.3** 정리 검색: 로컬 + LeanSearch + Loogle, 폴백 시 이유 보고.
- **v0.4** 논문: arXiv / Semantic Scholar 검색, LaTeX 정리 추출, Mathlib 후보 매칭.
- **v0.5** 장기 오케스트레이션: JSON 블루프린트와 의존성 스케줄링, 독립 검증 게이트.
- **v0.6** 견고성: 일시 오류 재시도, 루프 가드, 프로젝트 수준 검증, `/status`.
- **v0.7** 터미널 경험: UI 개편, 스피너, Enter 승인, Tab 자동완성과 히스토리.
- **v0.8** 사용성 마감: `--setup` 마법사, 여러 줄 이어쓰기, 실행 가능한 오류 힌트, 영어 중심 다국어 README와 실제 화면 스크린샷.

자세한 내용은 [docs/ROADMAP.md](docs/ROADMAP.md)와 [CHANGELOG.md](CHANGELOG.md)(중국어)를 참고하세요.

## 버전 관리

시맨틱 버저닝(`MAJOR.MINOR.PATCH`). `0.x` 단계에서는 마이너 증가가 기능 추가를 뜻합니다. 모든 릴리스에 로컬 태그(`v0.1.0` … `v0.8.0`)를 붙이고 [CHANGELOG.md](CHANGELOG.md)에 기록합니다. 커밋 메시지는 `feat` / `fix` / `docs` / `test` / `chore` / `refactor` 접두사를 사용합니다.

## 라이선스

[MIT](LICENSE)

## 감사

LeanPilot은 Lean 4와 Mathlib 커뮤니티의 위에 서 있으며, LeanSearch, Loogle, arXiv, Semantic Scholar와 연동합니다. 독립 도구로서 이 프로젝트들과 제휴 관계가 없습니다.
