# Frontend 규칙

- TypeScript strict 설정을 기본으로 한다.
- 서버에서 결정하는 권한·금액·상태·정책을 클라이언트에서 최종 판단하지 않는다.
- API 계약을 임의로 복제하거나 임시 타입으로 불일치를 감추지 않는다.
- 로딩·빈 상태·오류·성공·권한 없음 상태를 구현한다.
- 비동기 요청의 race condition, 중복 제출, stale data를 고려한다.
- `dangerouslySetInnerHTML` 사용 금지.
- 접근성 있는 semantic HTML, label, keyboard focus를 사용한다.
- 컴포넌트는 책임에 맞게 분리하고 과도한 전역 상태를 피한다.
