<p align="center"><img src="assets/banner.png" width="100%" alt="korean-humanizer. AI가 쓴 한국어 문서를 자연스럽게"></p>

<p align="center">한국어 · <a href="README.en.md">English</a></p>

AI로 쓴 보고서, 메일, 발표자료를 한국 실무자가 쓴 글처럼 고쳐 주는 스킬입니다. 고친 뒤에는 숫자, 날짜, 약속이 원문과 같은지 대조합니다. 워드, 파워포인트, 엑셀, 한글(hwpx) 파일은 서식을 그대로 두고 글만 바꿉니다.

Claude Code, Codex, Antigravity, Cursor, GitHub Copilot, Gemini CLI, OpenCode와 Claude 앱에 설치할 수 있습니다. [설치 방법 보기](#설치)

## 이렇게 바뀝니다

빨간 줄이 고치기 전, 초록 줄이 고친 뒤입니다. 바뀐 낱말은 더 진하게 칠했습니다.

<p>
<picture>
  <source media="(max-width: 600px) and (prefers-color-scheme: dark)" srcset="assets/examples-mobile-dark.svg">
  <source media="(max-width: 600px)" srcset="assets/examples-mobile-light.svg">
  <source media="(prefers-color-scheme: dark)" srcset="assets/examples-dark.svg">
  <img src="assets/examples-light.svg" width="100%" alt="메일, 보고서, 제안서, 공지, 블로그와 자기소개서의 문장 18쌍을 고치기 전과 후로 나란히 비교한 그림. 같은 내용이 아래 '글자로 보기'에 있습니다.">
</picture>
</p>

흔히 쓰는 업무 문서 8개를 만들어 이 스킬로 세 번씩 고치고, 그 결과에서 고른 문장입니다.

<details>
<summary>글자로 보기</summary>

**메일**

```diff
- 바쁘신 와중에도 회의에 참석해 주셔서 진심으로 감사드립니다.
+ 바쁘신데 회의에 참석해 주셔서 감사합니다.

- 금일 회의에서 논의된 주요 사항을 아래와 같이 공유드립니다.
+ 오늘 회의에서 나온 주요 내용을 공유드립니다.

- 행사 문구는 영업팀과의 협의를 통해 결정하는 것으로 정리되었습니다.
+ 행사 문구는 영업팀과 협의해 정하기로 했습니다.

- 누락된 내용이나 추가적인 의견이 있으실 경우 언제든지 편하게 말씀해 주시기 바랍니다.
+ 빠진 내용이나 다른 의견이 있으면 편하게 말씀해 주세요.

- 지난번 미팅에서 귀중한 시간을 내어 주셔서 진심으로 감사드립니다.
+ 지난번 미팅 때 시간 내주셔서 감사합니다.
```

**보고서**

```diff
- 홈페이지 개편과 관련하여 디자인팀과의 협의를 진행 중에 있습니다.
+ 홈페이지 개편 관련 디자인팀과 협의 중

- 자료 취합 과정에서의 지연으로 인해 보고서 작성 일정에 차질이 발생하였습니다.
+ 자료 취합이 늦어져 보고서 작성 일정에 차질 발생

- 테스트 결과를 바탕으로 개선 방향성을 도출하고자 합니다.
+ 테스트 결과를 보고 개선 방향 정리
```

**제안서**

```diff
- 결재 한 건을 처리하는 데 평균 3일의 시간이 소요되고 있는 상황입니다.
+ 결재 한 건을 처리하는 데 평균 3일이 걸립니다.

- 모바일 결재 기능을 통해 언제 어디서나 결재를 진행할 수 있습니다.
+ 모바일로 언제 어디서나 결재할 수 있습니다.

- 도입에는 약 2개월의 기간이 소요될 것으로 예상됩니다.
+ 도입에는 약 2개월이 걸릴 것으로 예상합니다.
```

**공지**

```diff
- 보다 쾌적한 근무 환경 조성을 위해 사무실 이전을 진행하게 되었습니다.
+ 더 쾌적한 환경에서 일할 수 있도록 사무실을 옮깁니다.

- 개인 물품에 대한 정리는 18일 금요일까지 완료해 주시기 바랍니다.
+ 개인 물품은 18일 금요일까지 정리해 주십시오.

- 서비스 이용에 불편을 드리게 된 점 진심으로 사과의 말씀을 드립니다.
+ 이용에 불편을 드려 죄송합니다.
```

**블로그와 자기소개서**

```diff
- 최근 재택근무가 확산됨에 따라 시간 관리의 중요성이 더욱 부각되고 있습니다.
+ 최근 재택근무가 늘면서 시간 관리가 더 중요해졌습니다.

- 점심시간을 정해 두는 것 또한 하나의 좋은 방법이 될 수 있습니다.
+ 점심시간을 정해 두는 것도 좋습니다.

- 저는 2년간 온라인 쇼핑몰에서 고객 상담 업무를 수행하였습니다.
+ 온라인 쇼핑몰에서 2년간 고객 상담을 맡았습니다.

- 하루 평균 60건의 문의를 처리하며 문제 해결 능력을 함양할 수 있었습니다.
+ 하루 평균 60건의 문의를 처리하면서 문제 해결 능력을 키웠습니다.
```

</details>

## 설치

### Claude Code

```
/plugin install korean-humanizer --marketplace PoSTMEDIA-AI/korean-humanizer
```

### Codex

```bash
codex plugin marketplace add PoSTMEDIA-AI/korean-humanizer
codex plugin add korean-humanizer@postmedia-korean-humanizer
```

### Antigravity

```bash
agy plugin install https://github.com/PoSTMEDIA-AI/korean-humanizer
```

### Cursor, GitHub Copilot, Gemini CLI, OpenCode 등

```bash
npx skills add PoSTMEDIA-AI/korean-humanizer -g
```

Node.js 22.20 이상이 필요합니다. Node.js 없이 설치하는 방법과 업데이트 방법은 [설치 안내](docs/install.md)에 있습니다.

### Claude 앱

[korean-humanizer.zip](https://github.com/PoSTMEDIA-AI/korean-humanizer/releases/latest/download/korean-humanizer.zip)을 받아 설정의 스킬 메뉴에 올립니다.

## 사용법

글을 붙여 넣거나 파일 이름을 알려 주고 평소처럼 부탁하면 됩니다.

- "이 메일 AI 티 좀 빼줘"
- "제안서.pptx 자연스럽게 다듬어줘"
- "이 보고서 뜻이 바뀌지 않게 조심스럽게 고쳐줘"

스킬이 알아서 켜지지 않으면 이름을 부르세요. 대부분은 `/korean-humanizer`이고, Codex는 `$korean`까지 입력한 뒤 목록에서 고릅니다.

원본은 그대로 두고 같은 폴더에 "제안서_수정.pptx"처럼 새 파일을 만듭니다. "조심스럽게"라고 하면 원문을 더 많이 남기지만 AI 티도 더 남습니다.

## 고친 뒤에 알려 주는 것

원문에서 앞뒤가 맞지 않는 곳은 마음대로 고치지 않고 알려 줍니다. 아래는 송년 행사 공지를 고치고 실제로 알린 내용입니다.

> **원문에서 앞뒤가 다른 곳**
>
> 일시는 "12월 18일(금)"인데, 본문에는 "행사 당일인 17일"로 되어 있습니다.

'검토 중', '예정', '약 2개월' 같은 말도 그대로 지킵니다. 이런 말이 빠지면 예상이 약속으로 읽히기 때문입니다. 계약서와 약관은 맞춤법만 고치고 나머지는 제안으로 알립니다.

## 고칠 수 있는 파일

| 형식 | 하는 일 |
|---|---|
| docx, pptx, xlsx, hwpx, html | 글만 바꾸고 서식, 그림, 수식, 링크는 그대로 둡니다. Python 3.8 이상이 필요합니다 |
| md, txt, csv, 붙여 넣은 글 | 바로 고칩니다 |
| hwp, doc, ppt, xls | hwpx, docx, pptx, xlsx로 다시 저장해 주세요 |
| pdf | PDF로 만들기 전의 원본 문서를 주세요 |

## 내 말투로 맞추기

`.korean-humanizer.md` 파일에 원하는 말투를 적어 두면 고칠 때마다 따릅니다.

```markdown
- 블로그는 해요체로 쓴다
- '고객님' 대신 '고객'이라고 쓴다
- 보고서 제목은 명사형으로 끝낸다
```

작업 폴더에 두면 그 폴더에만, 사용자 폴더(Windows는 C:\Users\내 이름)에 두면 모든 작업에 적용됩니다.

## 알아 두세요

- **문서 내용은 쓰고 있는 AI 서비스로 전송됩니다.** 회사 문서를 넣어도 되는지 먼저 확인하세요.
- **밖으로 보내기 전에 꼭 읽어 보세요.** 대조하면서 놓치는 곳이 있을 수 있습니다.
- **글솜씨만 보면 스킬 없이 잘 부탁한 결과와 뚜렷한 차이가 없었습니다.** 가상 문서 16개를 Claude Opus 5.6으로 고치고 AI가 순위를 매긴 결과입니다. 이 스킬의 장점은 서식을 지키며 파일을 고치고, 원문과 대조하고, 어긋난 곳을 알려 주는 데 있습니다. 못했던 결과까지 [실험 기록](docs/experiments.md)에 적었습니다.
- **설치는 Claude Code와 Codex에서만 직접 확인했습니다.** 문서를 고치는 시험은 Claude Code에서 했습니다. 다른 도구의 설치 방법은 각 공식 문서를 따랐습니다.
- **고친 파일은 LibreOffice로만 열어 봤습니다.** Word, PowerPoint, Excel, 한글에서는 아직 확인하지 못했으니, 처음 쓸 때는 파일을 꼭 열어 보세요.
- AI 탐지기를 피하는 도구가 아닙니다. 학교, 공모전, 채용의 AI 사용 규정은 그대로 지켜야 합니다.

## 이상하게 고쳤다면

[이슈](https://github.com/PoSTMEDIA-AI/korean-humanizer/issues/new/choose)에 원문, 고친 글, 원했던 글을 남겨 주세요. 누구나 볼 수 있으니 회사와 사람 이름, 금액은 지어낸 내용으로 바꿔 주세요.

## 참고한 자료

[blader/humanizer](https://github.com/blader/humanizer), [im-not-ai](https://github.com/epoko77-ai/im-not-ai), [k-skill](https://github.com/NomaDamas/k-skill), [Wikipedia: Signs of AI writing](https://en.wikipedia.org/wiki/Wikipedia:Signs_of_AI_writing), 국립국어원 [한국어기초사전](https://krdict.korean.go.kr)을 참고했습니다. 문장을 그대로 가져온 곳은 없습니다.

[Apache 2.0 라이선스](LICENSE) · [바뀐 점](CHANGELOG.md) · [함께 고치기](CONTRIBUTING.md)
