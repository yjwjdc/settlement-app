# Frontend

딜러 월별 정산 시스템의 프론트엔드. React + TypeScript(strict) + Vite + Tailwind CSS.

## 요구 사항

- Node.js 20 이상, npm

## 설치

```bash
cd frontend
npm ci
```

## 실행

```bash
npm run dev
```

- 개발 서버: <http://localhost:5173>
- `/api` 요청은 Vite 프록시를 통해 Backend(`http://localhost:8000`)로 전달된다. Backend를 먼저 실행한다(`backend/README.md` 참고).

## 검사 명령

| 명령                    | 내용                                            |
| ----------------------- | ----------------------------------------------- |
| `npm run test -- --run` | Vitest + React Testing Library (jsdom) 1회 실행 |
| `npm run test`          | Vitest watch 모드                               |
| `npm run lint`          | ESLint (TypeScript, React Hooks 규칙, 경고 0개) |
| `npm run format:check`  | Prettier 형식 검사                              |
| `npm run format`        | Prettier 형식 적용                              |
| `npm run typecheck`     | `tsc --noEmit` (strict)                         |
| `npm run build`         | 타입 검사 후 프로덕션 빌드(`dist/`)             |

CI(`.github/workflows/ci.yml`의 Frontend job)는 `npm ci` 후 lint, format:check, typecheck, test, build를 실행한다.

## pre-commit

루트의 `.pre-commit-config.yaml`에 Frontend 빠른 검사(eslint, prettier --check)가 있다.
훅은 `frontend/node_modules`의 도구를 사용하므로 먼저 `frontend/`에서 `npm ci`를 실행해야 한다.

```bash
pre-commit install          # 1회
pre-commit run --all-files  # 수동 전체 검사
```

## API 클라이언트

`src/api/client.ts`의 `apiRequest<T>(path, options)`로 Backend를 호출한다.

- 경로는 `/api` 아래 기준으로 넘긴다. 예: `apiRequest('/health')` → `GET /api/health`
- `options.actor`(`{ type: 'MANAGER' | 'DEALER', id }`)를 넘기면 `X-Actor-Type`, `X-Actor-Id` 헤더를 보낸다. 이 헤더는 보안 경계가 아니며 권한은 서버가 판단한다.
- `options.query`의 `undefined`/`null`/빈 문자열 값은 생략된다. `options.body`는 JSON으로 직렬화된다.
- `options.signal`(AbortSignal)로 요청을 취소할 수 있다.
- 실패 시 `src/api/errors.ts`의 오류를 던진다.
  - `ApiError`: 서버 오류 응답. `status`, `code`(스펙 8.2 코드 또는 `UNKNOWN_ERROR`), `serverMessage`
  - `NetworkError`: 응답을 받지 못함(서버 중단, 네트워크 단절 등)
  - `RequestCancelledError`: 호출 측이 취소함
- 화면에는 `getUserMessage(error)`가 돌려주는 문구만 표시한다. `serverMessage`를 그대로 렌더링하지 않는다.
