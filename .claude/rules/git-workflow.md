# Git / GitHub 규칙

- Issue 하나당 기능 브랜치 하나, PR 하나를 기본으로 한다.
- 브랜치 이름: `feature/<issue-number>-<short-name>`.
- Main만 GitHub Issue 생성, PR 생성, Merge를 담당한다.
- 구현 Agent는 지정 브랜치에서 자기 영역의 변경을 커밋·푸시할 수 있다.
- Reviewer와 QA는 Git 쓰기 명령을 수행하지 않는다.
- PR 본문에 `Closes #<issue-number>`와 검증 결과를 포함한다.
- Reviewer APPROVED, QA PASS, 필수 CI 통과 전 Merge 금지.
- Squash Merge를 기본으로 한다.
- Merge 후 GitHub에서 실제 merged 상태를 확인한다.
- force push, reset --hard, 무단 rebase 금지.
