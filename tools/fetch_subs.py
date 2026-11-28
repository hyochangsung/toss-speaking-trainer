#!/usr/bin/env python3
"""유튜브 자동 자막을 받아 subs/<영상ID>.txt 로 저장하고 subs/index.json 목록을 갱신한다.

사용법: python3 tools/fetch_subs.py <유튜브 URL 또는 영상 ID> [...]
필요: yt-dlp (brew install yt-dlp)

json3 자막의 단어별 시각을 써서, 한 줄에 한국어와 영어가 섞여 있으면
언어가 바뀌는 단어의 실제 시각에서 줄을 나눈다.
출력 형식은 앱의 「타임스탬프 자막」 파서가 그대로 읽는 형식이다.
  3:12.40
  This is a picture at
"""
import json, re, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SUBS = ROOT / "subs"
HANGUL = re.compile(r"[가-힣]")
LATIN = re.compile(r"[A-Za-z]")


def lang_of(word):
    if HANGUL.search(word):
        return "ko"
    if LATIN.search(word):
        return "en"
    return None


def fmt(sec):
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return (f"{int(h)}:{int(m):02d}:{s:05.2f}" if h else f"{int(m)}:{s:05.2f}")


def cues_from_json3(data):
    out = []
    for ev in data.get("events", []):
        segs = ev.get("segs")
        if not segs:
            continue
        start = ev["tStartMs"]
        cur = None
        for seg in segs:
            text = seg.get("utf8", "").replace("\n", " ")
            if not text.strip():
                continue
            t = (start + seg.get("tOffsetMs", 0)) / 1000
            lang = lang_of(text)
            if cur is None or (lang and cur["lang"] and lang != cur["lang"]):
                cur = {"t": t, "lang": lang, "text": text.strip()}
                out.append(cur)
            else:
                cur["text"] += (" " if text.startswith(" ") or not cur["text"] else "") + text.strip()
                cur["lang"] = cur["lang"] or lang
    return [c for c in out if c["text"]]


def pick_track(files):
    # 원본 음성의 자동 자막(ko-orig)을 우선 쓴다. 번역 자막은 영어 부분이 사라진다.
    for pref in ("ko-orig", "ko"):
        for f in files:
            if f.name.endswith(f".{pref}.json3"):
                return f
    return None


def fetch(target):
    url = target if target.startswith("http") else f"https://www.youtube.com/watch?v={target}"
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(
            ["yt-dlp", "--skip-download", "--write-auto-subs", "--write-subs",
             "--sub-langs", "ko-orig,ko", "--sub-format", "json3",
             "--print-to-file", "%(id)s\t%(title)s", f"{tmp}/meta.tsv",
             "-o", f"{tmp}/%(id)s.%(ext)s", url],
            check=True,
        )
        vid, title = (Path(tmp) / "meta.tsv").read_text(encoding="utf-8").strip().split("\t", 1)
        track = pick_track(list(Path(tmp).glob("*.json3")))
        if not track:
            sys.exit(f"{vid}: 한국어 자막이 없어요")
        cues = cues_from_json3(json.loads(track.read_text(encoding="utf-8")))

    SUBS.mkdir(exist_ok=True)
    body = "\n".join(f"{fmt(c['t'])}\n{c['text']}" for c in cues) + "\n"
    (SUBS / f"{vid}.txt").write_text(body, encoding="utf-8")

    index_path = SUBS / "index.json"
    index = json.loads(index_path.read_text(encoding="utf-8")) if index_path.exists() else []
    index = [v for v in index if v["id"] != vid] + [{"id": vid, "title": title}]
    index_path.write_text(json.dumps(index, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"저장: subs/{vid}.txt ({len(cues)}줄) · {title}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    for arg in sys.argv[1:]:
        fetch(arg)
