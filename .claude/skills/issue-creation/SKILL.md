---
name: issue-creation
description: 사용자가 최종 승인한 스펙을 바탕으로 GitHub Issues를 생성한다.
disable-model-invocation: true
---

# GitHub Issue 생성

사전 조건:
- 최종 스펙 파일이 존재한다.
- 사용자가 명시적으로 승인했다.
- GitHub CLI 인증 및 현재 저장소를 확인했다.

절차:
1. `git remote -v`, `gh repo view`, `gh auth status`로 저장소와 인증을 확인한다.
2. 기존 열린 Issue를 검색해 중복 여부를 확인한다.
3. 스펙의 작업 목록과 의존성 순서를 재확인한다.
4. Issue 하나씩 생성하고 반환된 번호와 URL을 기록한다.
5. Issue 본문에 스펙 경로·섹션, 목적, 범위, 비범위, 선행 Issue, 담당 Agent, 테스트 계획, Acceptance Criteria, 완료 조건을 포함한다.
6. Issue 간 연결 관계를 본문에 명시한다.
7. 생성된 Issue 목록을 사용자에게 보고한다.

주의:
- 승인되지 않은 스펙으로 Issue를 생성하지 않는다.
- Issue 제목이나 범위를 임의로 변경하지 않는다.
- GitHub 명령 결과가 성공인지 확인하기 전 성공했다고 보고하지 않는다.
