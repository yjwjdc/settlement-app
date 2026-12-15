# 딜러 월별 정산 시스템

딜러의 처방 실적으로 월별 수수료 정산액을 계산하고, 정산 담당자가 딜러별로 확정하는 웹 앱입니다.

- Backend: Python 3.12+, FastAPI, SQLAlchemy 2, Alembic, SQLite
- Frontend: React, TypeScript(strict), Vite, Tailwind CSS
- 스펙: `docs/specs/settlement.md`

## 실행 방법

필요한 것: Python 3.12 이상, Node.js 20.19 이상. 터미널 두 개를 씁니다.

### 1. Backend — http://127.0.0.1:8000

```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
python -m pip install -e ".[dev]"
python -m app.seed          # DB 생성 + 예시 데이터 입력 (다시 실행하면 초기화)
uvicorn app.main:create_app --factory --reload
```

확인: http://127.0.0.1:8000/api/health → `{"status":"ok"}`

### 2. Frontend — http://localhost:5173

```bash
cd frontend
npm ci
npm run dev
```

### 3. 써 보기

1. 화면 위쪽에서 사용자(정산담당자 또는 딜러)와 월을 고릅니다. 예시 데이터는 2026-09 ~ 2026-12 처방입니다.
2. **정산 요약** 탭에서 딜러 행을 누르면 처방 상세 모달이 열립니다.
3. 정산담당자는 행마다 [확정]을 누를 수 있습니다. 확정은 처방월 다음 달 15일 00:00(KST)부터 가능합니다(예: 2026-10, 2026-11 월).
4. **수수료율** 탭에서 (딜러, 상품)별 적용 수수료율을 봅니다.
5. 딜러를 고르면 본인 데이터만 보이고, 회사 수입과 제약사 수수료율 열이 사라집니다. 휴대폰 폭(768px 미만)에서는 표 대신 카드로 보입니다.

예시 데이터(딜러 5, 제약사 3, 상품 8, 처방 32건)의 처방 id별 시나리오는 `backend/README.md`의 "시나리오별 재현 데이터"에 있습니다.

## 시험 돌리는 방법

```bash
# backend/
pytest                  # 722개
ruff check .
ruff format --check .
mypy .

# frontend/
npm run test -- --run   # 220개
npm run lint
npm run format:check
npm run typecheck
npm run build
```

같은 검사가 GitHub Actions(`.github/workflows/ci.yml`)에서 `main` 대상 PR과 push마다 실행됩니다.

## 못 한 것

- **로그인 없음**: 사용자는 화면 위 드롭다운으로 고르고, 요청 헤더(`X-Actor-Type`, `X-Actor-Id`)로 전달합니다. 권한 검사는 서버에서 하지만, 헤더는 바꿔 보낼 수 있습니다. 실제 운영에는 인증이 먼저 필요합니다.
- **확정 취소·이월 지급 없음**: 딜러를 확정한 뒤 늦게 제출되거나 승인된 그 딜러의 처방은 어느 정산에도 지급되지 않습니다.
- **데이터 입력 화면 없음**: 처방, 수수료율, 이벤트는 예시 데이터(Seeder)로만 넣습니다. Seeder는 확인 없이 DB를 비웁니다.
- **수수료율 탭은 확정 월에도 현재 기준으로 계산**합니다. 정산 금액은 확정 시점 값으로 고정됩니다.

## 문서

- `docs/specs/settlement.md` — 승인된 스펙(규칙, API, 인수 조건)
- `CLAUDE.md`, `.claude/` — AI에 준 규칙 파일, 에이전트 설정

## (선택) 에이전트 모니터

Claude Code 에이전트의 작업 상태를 브라우저에서 보는 개발용 도구입니다. 앱 실행에는 필요 없습니다.

1. `.claude/settings.local.json`의 `hooks`에서 `UserPromptSubmit`, `PreToolUse`, `PostToolUse`, `Stop`, `SubagentStart`, `SubagentStop`, `SessionEnd` 이벤트에 아래 명령을 등록하고 Claude Code를 다시 시작합니다.
   `python -X utf8 "$CLAUDE_PROJECT_DIR/.claude/monitor/hook.py"`
2. 저장소 루트에서 `python .claude/monitor/server.py`를 실행하고 http://127.0.0.1:8765 를 엽니다.

로그(`.claude/monitor/events.jsonl`)에는 입력한 프롬프트의 앞 120자가 남으며, Git에는 올리지 않습니다.
