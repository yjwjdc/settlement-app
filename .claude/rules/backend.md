# Backend 규칙

- API 입력과 출력은 명시적인 Pydantic schema로 정의한다.
- 인증(Authentication)과 인가(Authorization)를 구분하고 서버에서 강제한다.
- SQLAlchemy 세션·트랜잭션 생명주기를 명확히 한다.
- DB 스키마 변경은 Alembic migration으로 관리한다.
- 기존 migration은 수정하지 않고 새 migration을 추가한다.
- 외부 서비스 호출은 timeout, 오류, retry, idempotency를 고려한다.
- 비동기 endpoint에서 blocking 작업을 직접 실행하지 않는다.
- 쿼리 수, N+1, 인덱스, pagination을 검토한다.
- 도메인 불변식은 서비스 계층과 테스트로 보장한다.
- 테스트 DB는 개발 DB와 분리한다.
