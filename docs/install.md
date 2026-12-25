# 설치 안내

어느 도구에 설치해도 같은 스킬이 들어갑니다. 도구마다 설치 명령과 부르는 방법만 다릅니다.

## 도구별 명령

| 도구 | 설치 | 부르기 | 업데이트 |
|---|---|---|---|
| Claude Code | `/plugin install korean-humanizer --marketplace PoSTMEDIA-AI/korean-humanizer` | `/korean-humanizer` | `claude plugin marketplace update postmedia-korean-humanizer`<br>`claude plugin update korean-humanizer@postmedia-korean-humanizer` |
| Codex | `codex plugin marketplace add PoSTMEDIA-AI/korean-humanizer`<br>`codex plugin add korean-humanizer@postmedia-korean-humanizer` | `$`를 치고 목록에서 고르기 | `codex plugin marketplace upgrade postmedia-korean-humanizer` |
| Antigravity | `agy plugin install https://github.com/PoSTMEDIA-AI/korean-humanizer` | `/korean-humanizer` | 설치 명령을 다시 실행 |
| GitHub Copilot CLI | `copilot plugin marketplace add PoSTMEDIA-AI/korean-humanizer`<br>`copilot plugin install korean-humanizer@postmedia-korean-humanizer` | `/korean-humanizer` | `copilot plugin update korean-humanizer` |
| VS Code | 명령 팔레트에서 **Chat: Install Plugin from Source**를 고르고 저장소 주소 입력 | `/`를 치고 고르기 | **Chat: Update Plugins** |
| Cursor | `npx skills add PoSTMEDIA-AI/korean-humanizer -g -a cursor` | `/korean-humanizer` | `npx skills update korean-humanizer -g` |
| Gemini CLI | `npx skills add PoSTMEDIA-AI/korean-humanizer -g -a gemini-cli` | 말로 부탁 | 위와 같음 |
| OpenCode | `npx skills add PoSTMEDIA-AI/korean-humanizer -g -a opencode` | `@korean-humanizer` | 위와 같음 |
| Claude 앱 | [korean-humanizer.zip](https://github.com/PoSTMEDIA-AI/korean-humanizer/releases/latest/download/korean-humanizer.zip)을 스킬 메뉴에 올리기 | 말로 부탁 | ZIP을 다시 올리기 |

`npx skills`는 Node.js 22.20 이상이 필요합니다. 도구 이름(`-a`)을 빼면 어디에 설치할지 물어봅니다.

이 가운데 직접 설치해 본 것은 Claude Code와 Codex입니다. 나머지는 각 도구의 공식 문서를 보고 적었습니다. 안 되는 곳이 있으면 [이슈](https://github.com/PoSTMEDIA-AI/korean-humanizer/issues/new/choose)로 알려 주세요.

## Node.js 없이 설치하기

GitHub CLI 2.90 이상이 있으면 아래 한 줄로 설치합니다. Codex, Cursor, Copilot CLI, Gemini CLI, OpenCode가 함께 읽는 폴더(`~/.agents/skills`)에 들어갑니다.

```bash
gh skill install PoSTMEDIA-AI/korean-humanizer korean-humanizer --agent universal --scope user
```

## Claude Code에서 한 줄 설치가 안 될 때

Claude Code를 업데이트하거나, 두 줄로 나눠 입력하세요.

```
/plugin marketplace add PoSTMEDIA-AI/korean-humanizer
/plugin install korean-humanizer@postmedia-korean-humanizer
```

## 스킬이 켜지지 않을 때

- 이름을 직접 부르세요. 최신 Codex는 스킬 이름만 먼저 읽기 때문에 "AI 티 빼줘"라고만 하면 켜지지 않을 수 있습니다.
- 같은 이름의 다른 스킬이 이미 있는지 확인하세요. `korean-humanizer`라는 이름을 쓰는 스킬이 여럿 있습니다.
- 한 도구에 두 가지 방법으로 겹쳐 설치하지 마세요.

## Python

docx, pptx, xlsx, hwpx, html 파일을 고치려면 Python 3.8 이상이 필요합니다. 다른 패키지는 설치하지 않아도 됩니다. md, txt, 붙여 넣은 글은 Python 없이 고칩니다.
