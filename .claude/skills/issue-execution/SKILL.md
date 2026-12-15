---
name: issue-execution
description: 승인된 스펙과 GitHub Issue 하나를 순차적으로 구현·검증·Merge한다.
disable-model-invocation: true
---

# 이슈 실행

사전 확인:
- 현재 활성 Issue가 하나인지 확인한다.
- 선행 Issue가 모두 Merge되었는지 확인한다.
- working tree와 현재 브랜치, 사용자 변경을 확인한다.
- Issue와 승인된 Spec을 읽는다.

절차:
1. Main이 Issue를 Backend 또는 Frontend Agent에 위임한다.
2. 구현 Agent가 테스트를 먼저 작성하고 실패 근거를 기록한다.
3. 구현 Agent가 기능을 구현하고 관련 테스트·정적 검사를 실행한다.
4. 구현 Agent가 변경 파일·설계·테스트·위험을 보고한다.
5. Main이 실제 diff와 테스트 출력을 확인한다.
6. Reviewer Agent를 읽기 전용으로 실행한다.
7. `CHANGES_REQUESTED`이면 담당 구현 Agent에게 수정 위임 후 다시 리뷰한다.
8. `APPROVED`이면 QA Agent를 실행한다.
9. QA `FAIL`이면 재현 테스트와 근거를 전달해 구현 Agent에게 수정 위임한다.
10. QA `PASS`일 때만 PR을 준비한다.
11. Main이 PR을 생성한다. PR 본문에는 `Closes #N`, 스펙, 구현 요약, 테스트, 리뷰, QA 결과를 포함한다.
12. GitHub Actions 필수 검사와 PR 상태를 확인한다.
13. 모든 필수 조건 통과 후 Main이 Squash Merge한다.
14. GitHub에서 PR의 merged 상태와 대상 브랜치를 확인한다.
15. Issue 완료 상태를 확인하고 다음 Issue를 시작한다.

실패 처리:
- 수정·재검증은 최대 3회.
- 3회 실패, 동일 원인 반복, 스펙 충돌, 데이터 손실 위험, 보안 우려가 있으면 중단하고 사용자에게 보고한다.
- Merge 결과를 확인할 수 없으면 다음 Issue로 넘어가지 않는다.
