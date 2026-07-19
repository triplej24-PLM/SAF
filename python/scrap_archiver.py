#!/usr/bin/env python3
"""
scrap_archiver.py
------------------
스크린 캡쳐 이미지 / 쇼츠·틱톡 영상 스크랩을 계층적(L1/L2/L3) 마크다운으로
자동 변환하는 스크립트.

동작 개요
  1) 이미지  -> tesseract OCR로 텍스트 추출
  2) 영상    -> ffmpeg로 프레임 3장 추출 -> 각 프레임 OCR -> 텍스트 병합
  3) (선택) Anthropic API로 원문을 요약해 L1(제목+1줄), 태그 자동 생성
     - ANTHROPIC_API_KEY 환경변수가 없으면 이 단계는 건너뛰고
       OCR 원문 앞부분을 그대로 L1 요약 자리에 채움 (토큰 비용 0)
  4) 항목별 마크다운 파일 저장 (L1/L2 포함, 원본 파일 경로는 L3 참조로만 남김)
  5) 전체 항목의 L1만 모은 INDEX.md 생성 -> Claude Project에서는
     평소엔 INDEX.md만 검색하고, 필요할 때만 개별 파일을 열람하도록 유도

사용법
  python3 scrap_archiver.py --input ./scraps --output ./archive
  python3 scrap_archiver.py --input ./scraps --output ./archive --summarize

필요 프로그램 (로컬 PC 기준)
  - tesseract-ocr      (이미지/프레임 OCR)
  - ffmpeg              (영상 프레임 추출)
  - pip install anthropic   (--summarize 옵션 사용 시)
"""

import argparse
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp"}
VIDEO_EXT = {".mp4", ".mov", ".webm", ".mkv"}


def run(cmd):
    """subprocess 실행 후 stdout 반환. 실패시 빈 문자열."""
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        return result.stdout
    except Exception as e:
        print(f"  [경고] 명령 실행 실패: {e}", file=sys.stderr)
        return ""


def ocr_image(image_path: Path) -> str:
    """tesseract로 이미지에서 텍스트 추출."""
    out_base = image_path.with_suffix("")
    run(["tesseract", str(image_path), str(out_base), "-l", "kor+eng"])
    txt_path = out_base.with_suffix(".txt")
    if txt_path.exists():
        text = txt_path.read_text(encoding="utf-8", errors="ignore")
        txt_path.unlink()  # 임시 파일 정리
        return text.strip()
    return ""


def extract_frames(video_path: Path, tmp_dir: Path, count: int = 3) -> list:
    """영상에서 균등 간격으로 프레임 count장 추출."""
    tmp_dir.mkdir(parents=True, exist_ok=True)
    duration_out = run([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(video_path)
    ])
    try:
        duration = float(duration_out.strip())
    except ValueError:
        duration = 10.0

    frames = []
    for i in range(count):
        ts = duration * (i + 1) / (count + 1)
        frame_path = tmp_dir / f"{video_path.stem}_f{i}.png"
        run(["ffmpeg", "-y", "-ss", str(ts), "-i", str(video_path),
             "-frames:v", "1", str(frame_path)])
        if frame_path.exists():
            frames.append(frame_path)
    return frames


def ocr_video(video_path: Path, tmp_dir: Path) -> str:
    """영상 프레임들을 OCR해서 합침."""
    frames = extract_frames(video_path, tmp_dir)
    texts = []
    for frame in frames:
        text = ocr_image(frame)
        if text:
            texts.append(text)
        frame.unlink(missing_ok=True)
    return "\n".join(texts)


def summarize_with_claude(raw_text: str, source_name: str):
    """Anthropic API로 제목/요약/태그 생성. 실패 시 None 반환."""
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key or not raw_text.strip():
        return None
    try:
        import anthropic
        client = anthropic.Anthropic(api_key=api_key)
        prompt = (
            "다음은 스크린샷/영상에서 OCR로 추출한 원문이다. "
            "형식만 정확히 지켜 답하라 (다른 말 금지):\n"
            "제목: <15자 이내>\n요약: <50자 이내 1줄 요약>\n태그: <쉼표로 구분된 태그 2~4개>\n\n"
            f"[원문]\n{raw_text[:1500]}"
        )
        resp = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=200,
            messages=[{"role": "user", "content": prompt}],
        )
        content = resp.content[0].text
        title = re.search(r"제목:\s*(.+)", content)
        summary = re.search(r"요약:\s*(.+)", content)
        tags = re.search(r"태그:\s*(.+)", content)
        return {
            "title": title.group(1).strip() if title else source_name,
            "summary": summary.group(1).strip() if summary else "",
            "tags": tags.group(1).strip() if tags else "",
        }
    except Exception as e:
        print(f"  [경고] 요약 실패({source_name}): {e}", file=sys.stderr)
        return None


def build_markdown(meta: dict, raw_text: str, source_path: Path) -> str:
    return f"""# {meta['title']}

**날짜**: {meta['date']}
**출처파일**: `{source_path.name}`
**태그**: {meta['tags']}

## L1 요약
{meta['summary']}

## L2 상세 (OCR 원문)
{raw_text.strip() or "_(추출된 텍스트 없음)_"}

## L3 원본 참조
- 경로: `{source_path}`
"""


def process_file(path: Path, tmp_dir: Path, summarize: bool):
    ext = path.suffix.lower()
    if ext in IMAGE_EXT:
        raw_text = ocr_image(path)
    elif ext in VIDEO_EXT:
        raw_text = ocr_video(path, tmp_dir)
    else:
        return None

    date_str = datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d")
    result = summarize_with_claude(raw_text, path.stem) if summarize else None
    if not result:
        fallback = raw_text.strip().replace("\n", " ")[:50] or "(내용 없음)"
        result = {"title": path.stem, "summary": fallback, "tags": "미분류"}

    meta = {
        "title": result["title"],
        "summary": result["summary"],
        "tags": result["tags"],
        "date": date_str,
    }
    return meta, raw_text


def main():
    parser = argparse.ArgumentParser(description="스크랩 -> 계층적 마크다운 변환기")
    parser.add_argument("--input", required=True, help="스크린샷/영상이 있는 폴더")
    parser.add_argument("--output", required=True, help="마크다운을 저장할 폴더")
    parser.add_argument("--summarize", action="store_true",
                         help="Anthropic API로 자동 요약/태그 생성 (ANTHROPIC_API_KEY 필요)")
    args = parser.parse_args()

    input_dir = Path(args.input)
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    tmp_dir = output_dir / "_tmp_frames"

    index_lines = ["# INDEX (L1 요약 전체)\n",
                   "> 평소 검색은 이 파일만 열어보고, 필요할 때만 개별 파일을 열람하세요.\n"]

    files = [p for p in input_dir.rglob("*")
             if p.suffix.lower() in IMAGE_EXT | VIDEO_EXT]
    print(f"총 {len(files)}개 파일 발견")

    for i, path in enumerate(files, 1):
        print(f"[{i}/{len(files)}] 처리 중: {path.name}")
        result = process_file(path, tmp_dir, args.summarize)
        if not result:
            continue
        meta, raw_text = result

        safe_name = re.sub(r"[^\w\-가-힣]", "_", meta["title"])[:40]
        out_path = output_dir / f"{meta['date']}_{safe_name}.md"
        out_path.write_text(build_markdown(meta, raw_text, path), encoding="utf-8")

        index_lines.append(
            f"- **[{meta['date']}] {meta['title']}** — {meta['summary']} "
            f"`({meta['tags']})` → [{out_path.name}]({out_path.name})"
        )

    (output_dir / "INDEX.md").write_text("\n".join(index_lines), encoding="utf-8")
    if tmp_dir.exists():
        for f in tmp_dir.glob("*"):
            f.unlink(missing_ok=True)
        tmp_dir.rmdir()

    print(f"\n완료: {output_dir}/INDEX.md 및 개별 파일 {len(files)}개 생성됨")


if __name__ == "__main__":
    main()
