---
name: code-review
description: 구현된 Issue의 diff를 승인 스펙과 비교해 독립적으로 검토한다.
disable-model-invocation: true
---

# 코드 리뷰

1. 승인 스펙과 Issue를 확인한다.
2. 변경 브랜치와 base 브랜치의 diff를 확인한다.
3. 변경 파일이 Issue 범위에 한정되는지 확인한다.
4. 기능 정확성, 권한, 보안, 동시성, 트랜잭션, 오류 처리, 성능, 유지보수성을 검토한다.
5. 테스트가 Acceptance Criteria와 실패 조건을 충분히 검증하는지 확인한다.
6. 필요하면 읽기 전용 테스트·정적 검사를 실행한다.
7. 문제를 심각도별로 보고한다.
8. 파일을 직접 수정하지 않는다.

판정:
- APPROVED
- CHANGES_REQUESTED
- NEEDS_DISCUSSION
