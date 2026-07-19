# python

Python subproject for the `anthropic` SDK, kept separate from the Next.js app.

```bash
python3 -m venv .venv
./.venv/bin/pip install -r requirements.txt
```

## scrap_archiver.py

스크린 캡쳐 이미지 / 쇼츠·틱톡 영상 스크랩을 계층적(L1/L2/L3) 마크다운으로 변환합니다.

시스템 의존성 (pip 설치 대상 아님, OS 패키지 매니저로 설치):
- `tesseract-ocr` (이미지/프레임 OCR, `kor+eng` 언어팩 포함)
- `ffmpeg` / `ffprobe` (영상 프레임 추출)

```bash
./.venv/bin/python scrap_archiver.py --input ./scraps --output ./archive
./.venv/bin/python scrap_archiver.py --input ./scraps --output ./archive --summarize  # ANTHROPIC_API_KEY 필요
```
