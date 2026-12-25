# 함께 고치기

가장 도움이 되는 것은 **이상하게 고친 문장**입니다. 원문, 고친 글, 원했던 글을 [이슈](https://github.com/PoSTMEDIA-AI/korean-humanizer/issues/new/choose)로 보내 주세요. 회사, 고객, 사람 이름과 금액은 가상의 내용으로 바꿔 주세요.

## 문장 규칙은 받지 않습니다

"이 표현을 쓰지 말라"는 규칙은 스킬에 더하지 않습니다. 문장 규칙을 자세히 적은 버전은 스킬 없이 부탁했을 때보다 글이 어색한 경우가 많았습니다. 자세한 내용은 [실험 기록](docs/experiments.md)에 있습니다. 대신 이런 것을 받습니다.

- 바뀌면 안 되는데 바뀐 사례와, 그것을 잡아낼 점검 항목
- 편집 도구(`scripts/doctext.py`)가 파일을 망가뜨리거나 글을 놓치는 사례
- Codex, Antigravity, Cursor 등 여러 도구에서 써 본 결과

## 코드를 고칠 때

파이썬 표준 라이브러리만 사용합니다. 코드를 고치기 전에, 지금 코드로는 실패하는 테스트부터 작성해 주세요.

```bash
python3 tests/test_doctext.py   # macOS, Linux
py -3 tests/test_doctext.py     # Windows
```
