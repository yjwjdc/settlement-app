---
name: qa-verification
description: 승인 스펙의 Acceptance Criteria를 테스트 코드와 실행 결과로 검증한다.
disable-model-invocation: true
---

# QA 검증

1. 승인 스펙과 Issue Acceptance Criteria를 읽는다.
2. Reviewer가 APPROVED인지 확인한다.
3. 정상·예외·경계·권한·중복·회귀 시나리오를 정리한다.
4. 필요한 테스트 코드를 테스트 디렉터리에만 추가한다.
5. 테스트 및 관련 전체 검증을 실행한다.
6. 실패 원인을 제품 코드·테스트·환경·외부 의존성으로 분류한다.
7. 제품 코드 변경이 필요하면 직접 수정하지 않고 담당 구현 Agent에게 요청한다.
8. 모든 Acceptance Criteria 결과와 실제 실행 명령을 보고한다.

판정:
- PASS
- FAIL
- BLOCKED

PASS가 아니면 PR 생성 단계로 넘어갈 수 없다.
