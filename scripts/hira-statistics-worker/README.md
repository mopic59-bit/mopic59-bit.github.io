# 심평원 질병정보서비스 조회

[공개 조회 화면](https://mopic59-bit.github.io/clinical-tools/hira-statistics/)은 방문자가 입력한 공공데이터포털 인증키를 현재 탭의 메모리에 보관하고 공식 API로 직접 요청합니다. 서비스 활용 승인은 [건강보험심사평가원 질병정보서비스](https://www.data.go.kr/data/15119055/openapi.do)에서 신청할 수 있습니다.

## 공용 인증키용 서버

이 디렉터리에는 같은 조회 화면을 공용 인증키로 서비스하는 별도 Worker의 소스가 있습니다. GitHub Pages는 공개 화면을 정적으로 제공합니다.

Node.js에서 `node scripts/hira-statistics-worker/build.mjs`를 실행하면 `scripts/hira-statistics-worker/dist/server/index.js`가 생성됩니다. 공용 인증키를 쓸 때는 Worker 호스팅의 비밀값으로 `HIRA_SERVICE_KEY`를 등록합니다.

대신 ChatGPT Sites 운영자 화면에서 키를 등록할 때는 인증된 사용자 정보를 제공하는 Sites 환경과 R2 바인딩 `CONFIG`가 필요합니다. 서버 비밀값 `SITE_OWNER_EMAIL`과 `CONFIG_WRAP_KEY`(무작위 32바이트의 Base64 표현)를 설정한 뒤 운영자가 `/manage`에서 심평원 키를 입력합니다. 외부 요청자가 사용자 인증 헤더를 직접 지정할 수 있는 환경에서는 이 운영자 경로를 활성화하지 마세요.
