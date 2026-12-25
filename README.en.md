<p align="center"><img src="assets/banner.png" width="100%" alt="korean-humanizer. Making AI-written Korean documents read naturally"></p>

<p align="center"><a href="README.md">한국어</a> · English</p>

An agent skill that rewrites AI-sounding Korean reports, emails and slides so they read as if a Korean colleague wrote them. It then checks numbers, dates and promises against the original. Word, PowerPoint, Excel and Hangul (hwpx) files keep their layout; only the text changes.

It installs in Claude Code, Codex, Antigravity, Cursor, GitHub Copilot, Gemini CLI, OpenCode and the Claude app.

## Before and after

"We sincerely thank you for sparing your precious time at the last meeting" becomes "Thank you for your time at the last meeting":

```diff
- 지난번 미팅에서 귀중한 시간을 내어 주셔서 진심으로 감사드립니다.
+ 지난번 미팅 때 시간 내주셔서 감사합니다.
```

"A situation in which an average of three days of time is being consumed" becomes "takes three days on average":

```diff
- 결재 한 건을 처리하는 데 평균 3일의 시간이 소요되고 있는 상황입니다.
+ 결재 한 건을 처리하는 데 평균 3일이 걸립니다.
```

"We offer our words of sincere apology" becomes "We are sorry":

```diff
- 서비스 이용에 불편을 드리게 된 점 진심으로 사과의 말씀을 드립니다.
+ 이용에 불편을 드려 죄송합니다.
```

The [Korean README](README.md) has 18 pairs, picked from real runs of the skill on eight everyday documents, three runs each.

## Install

**Claude Code**

```
/plugin install korean-humanizer --marketplace PoSTMEDIA-AI/korean-humanizer
```

**Codex**

```bash
codex plugin marketplace add PoSTMEDIA-AI/korean-humanizer
codex plugin add korean-humanizer@postmedia-korean-humanizer
```

**Antigravity**

```bash
agy plugin install https://github.com/PoSTMEDIA-AI/korean-humanizer
```

**Cursor, GitHub Copilot, Gemini CLI, OpenCode and others** (Node.js 22.20 or later)

```bash
npx skills add PoSTMEDIA-AI/korean-humanizer -g
```

**Claude app**: upload [korean-humanizer.zip](https://github.com/PoSTMEDIA-AI/korean-humanizer/releases/latest/download/korean-humanizer.zip) in the skill settings.

[All commands, including updates](docs/install.md) (Korean)

## Use

Paste text or name a file and ask in Korean, for example `제안서.pptx 자연스럽게 다듬어줘`. To call the skill by name, use `/korean-humanizer`; in Codex, type `$korean` and pick it from the list. The original stays untouched, and the result is saved next to it as `제안서_수정.pptx`.

Contradictions in the original are reported, not silently fixed. Contracts and terms get spelling fixes only.

Editing docx, pptx, xlsx, hwpx and html needs Python 3.8 or later and no other packages. Save hwp, doc, ppt and xls files in the newer format first. PDF is not edited.

To set your own style, put a `.korean-humanizer.md` file in the working folder or your home folder.

## Good to know

- The text of your document is sent to the AI service you use.
- Read the result before you send it; the check can miss things.
- The prose itself was not clearly better than a well-worded request without the skill, in a test on 16 invented documents edited with Claude Opus 5.6 and ranked by AI readers. What the skill adds is editing files without breaking them, checking against the original, and reporting contradictions. See the [full log](docs/experiments.md) (Korean).
- Installation was tested in Claude Code and Codex, and editing in Claude Code. Other install commands follow each tool's official docs.
- Edited files were opened in LibreOffice only, not yet in Word, PowerPoint, Excel or Hangul.
- This is not a tool for getting past AI detectors.

Found a bad edit? [Open an issue](https://github.com/PoSTMEDIA-AI/korean-humanizer/issues/new/choose) with names and amounts replaced by invented ones.

[Apache License 2.0](LICENSE)
