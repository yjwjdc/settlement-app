# Settlement Backend

FastAPI + SQLAlchemy 2.x + Alembic + SQLite 기반 정산 API 서버.

- Python 3.12 이상 (CI는 3.12 기준)
- 모든 명령은 `backend/` 디렉터리에서 실행한다.

## 설치

```bash
python -m venv .venv
# Windows (Git Bash): source .venv/Scripts/activate
# Windows (PowerShell): .venv\Scripts\Activate.ps1
# macOS / Linux:       source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

## 설정 (환경 변수)

| 변수 | 기본값 | 설명 |
|---|---|---|
| `DATABASE_URL` | `backend/settlement.db` 절대 경로의 SQLite URL | 개발 DB (gitignore 대상). 실행 위치(cwd)와 무관 |
| `CORS_ALLOWED_ORIGINS` | `http://localhost:5173` | 허용 origin, 쉼표로 구분. 개발용 프론트 origin만 둔다 |

테스트는 테스트마다 임시 디렉터리의 별도 SQLite 파일을 사용하며 개발 DB를 건드리지 않는다.

## DB migration

```bash
alembic upgrade head                              # 최신 스키마로 적용
alembic revision --autogenerate -m "<message>"    # 새 migration 생성 (기존 migration은 수정하지 않는다)
```

## 실행

```bash
uvicorn app.main:create_app --factory --reload
# 확인: GET http://127.0.0.1:8000/api/health -> {"status":"ok"}
```

## 검사

```bash
ruff check .
ruff format --check .
mypy .
pytest
```

저장소 루트에서 커밋 전 빠른 검사(ruff check / ruff format --check)는 `pre-commit`으로 실행한다.

```bash
pre-commit install          # 최초 1회, git hook 설치
pre-commit run --all-files  # 수동 실행
```

## 오류 응답 형식

모든 오류는 `{"error": {"code": "...", "message": "..."}}` 형식이다.

| 상황 | 상태 | code |
|---|---|---|
| 요청 검증 오류 | 422 | `VALIDATION_ERROR` |
| 없는 경로 | 404 | `NOT_FOUND` |
| 허용되지 않은 메서드 | 405 | `METHOD_NOT_ALLOWED` |
| 처리되지 않은 예외 | 500 | `INTERNAL_ERROR` (상세는 서버 로그에만 기록) |
| 도메인 오류 | 클래스별 | `app.errors.DomainError` 하위 클래스의 `code` |
