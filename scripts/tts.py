#!/usr/bin/env python3
"""Fish Audio s3-pro-free 免费配音：文本 → mp3。

key 只从环境变量 FISH_API_KEY（兼容别名 FISH_AUDIO_API_KEY）读，
或 ~/.config/fish-tts-free/key（0600）读，绝不打印。
模型名写死 HTTP header `model: s3-pro-free`——放错或漏放
会落到默认付费模型，不给覆盖开关。

用法：
  python3 tts.py --probe                       # 小调用探活免费窗口
  python3 tts.py "要读的文本" -o out.mp3
  python3 tts.py --file script.txt --voice <reference_id> -o out.mp3
  python3 tts.py --batch script.txt --outdir parts/   # 安全分段批量
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ENDPOINT = "https://api.fish.audio/v1/tts"
MODEL = "s3-pro-free"


def load_key():
    for name in ("FISH_API_KEY", "FISH_AUDIO_API_KEY"):
        val = os.environ.get(name, "").strip()
        if val:
            return val.removeprefix("Bearer ").strip()
    p = Path.home() / ".config" / "fish-tts-free" / "key"
    if p.exists():
        return p.read_text(encoding="utf-8").strip().removeprefix("Bearer ").strip()
    return ""


def synth_once(key, text, voice=None, fmt="mp3", timeout=120):
    body = {"text": text, "format": fmt}
    if voice:
        body["reference_id"] = voice
    req = urllib.request.Request(
        ENDPOINT,
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "model": MODEL,  # 必查项：模型名在 header，不在 body
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        ctype = resp.headers.get("Content-Type", "")
        chunks = []
        while True:
            chunk = resp.read(65536)
            if not chunk:
                break
            chunks.append(chunk)
        audio = b"".join(chunks)
        if not audio or "json" in ctype or "html" in ctype or "text" in ctype:
            raise ValueError(
                f"响应不是音频（Content-Type={ctype or '未知'}，{len(audio)} 字节）："
                f"{audio[:300].decode('utf-8', 'replace')}")
        return resp.status, audio


def synth(key, text, voice=None, fmt="mp3", timeout=120):
    """429/5xx/网络异常指数退避重试，连败 3 次再停。"""
    last = None
    for attempt in range(3):
        try:
            return synth_once(key, text, voice, fmt, timeout)
        except urllib.error.HTTPError as e:
            if e.code not in (429, 502, 503, 504) or attempt == 2:
                raise
            last = e
        except Exception as e:
            last = e
            if attempt == 2:
                raise
        time.sleep(2 ** attempt * 2)
    raise last


def split_segments(text, limit=200):
    """按句号/换行安全分段，不切断 [标签] 与 <tag>...</tag>。"""
    # 先按句末标点与换行切句，标签随句走
    parts = re.split(r"(?<=[。！？!?；;\n])", text)
    segs, cur = [], ""
    for part in parts:
        if not part.strip():
            continue
        if len(cur) + len(part) > limit and cur:
            segs.append(cur.strip())
            cur = part
        else:
            cur += part
    if cur.strip():
        segs.append(cur.strip())
    # 校验：每段方括号/尖括号配平，不配平就与下一段合并
    fixed, buf = [], ""
    for seg in segs:
        buf = (buf + seg) if buf else seg
        if buf.count("[") == buf.count("]") and \
                len(re.findall(r"<(?!/)", buf)) == len(re.findall(r"</", buf)):
            fixed.append(buf)
            buf = ""
    if buf:
        fixed.append(buf)
    return fixed


def fail_http(e):
    detail = e.read().decode("utf-8", "replace")[:500]
    hint = {
        401: "key 无效或与账号不匹配，查 FISH_API_KEY。",
        402: "先确认 header 里 model 是 s3-pro-free；若已是，"
             "免费窗口可能已结束（见 SKILL.md 时效口径）。",
        403: "无权限：查账号状态与 key 权限。",
        400: "参数问题：查 reference_id 与文本标签写法。",
        413: "文本太长：分段后逐段调（--batch）。",
        422: "参数校验失败：看返回详情逐项对。",
        429: "触发限流：已退避重试仍失败，降速后再跑，不要并发猛打。",
    }.get(e.code, "看返回详情；5xx 多为服务端问题，稍后重试。")
    print(f"[失败] HTTP {e.code}：{detail}\n提示：{hint}", file=sys.stderr)
    return 1


def main():
    ap = argparse.ArgumentParser(description="Fish s3-pro-free 免费配音")
    ap.add_argument("text", nargs="?", help="要合成的文本（可带 [情绪] 标签）")
    ap.add_argument("--file", help="从文件读文本合成一段")
    ap.add_argument("--batch", help="从文件读长文本，安全分段批量合成")
    ap.add_argument("--outdir", default="parts", help="批量输出目录")
    ap.add_argument("--voice", help="声线 reference_id（也可直接贴 fish.audio/m/<id> 链接）")
    ap.add_argument("-o", "--out", default="out.mp3", help="单段输出文件")
    ap.add_argument("--format", default="mp3", choices=["mp3", "wav", "opus", "pcm"])
    ap.add_argument("--timeout", type=int, default=120)
    ap.add_argument("--probe", action="store_true",
                    help="只发一句短文本探活免费窗口，不写文件")
    args = ap.parse_args()

    if sum(bool(x) for x in (args.text, args.file, args.batch)) > 1:
        print("[缺] text / --file / --batch 只能给一个。", file=sys.stderr)
        return 2

    key = load_key()
    if not key:
        print("[缺] 没找到 key：设环境变量 FISH_API_KEY，"
              "或把 key 放 ~/.config/fish-tts-free/key（0600）。"
              "注册与建 key 见 SKILL.md 第一步。", file=sys.stderr)
        return 2

    voice = args.voice
    if voice and "fish.audio/m/" in voice:
        voice = voice.rstrip("/").rsplit("/", 1)[-1]
        print(f"[提示] 已从链接提取 reference_id：{voice}", file=sys.stderr)

    def read_file(path):
        try:
            return Path(path).read_text(encoding="utf-8").strip()
        except OSError as e:
            print(f"[缺] 读不了文件 {path}：{e}", file=sys.stderr)
            return None

    try:
        if args.probe:
            status, audio = synth(key, "你好。", voice, args.format, args.timeout)
            print(f"[ok] 探活通过：HTTP {status}，收到 {len(audio)} 字节音频，"
                  "免费窗口还在。")
            return 0

        if args.batch:
            text = read_file(args.batch)
            if text is None:
                return 2
            segs = split_segments(text)
            if not segs:
                print("[缺] 文件里没有可合成的文本。", file=sys.stderr)
                return 2
            outdir = Path(args.outdir)
            outdir.mkdir(parents=True, exist_ok=True)
            manifest = []
            for i, seg in enumerate(segs, 1):
                status, audio = synth(key, seg, voice, args.format, args.timeout)
                name = f"{i:03d}.{args.format}"
                (outdir / name).write_bytes(audio)
                manifest.append(name)
                print(f"[ok] {i}/{len(segs)} HTTP {status} "
                      f"{len(audio)} 字节 → {outdir / name}")
                if i < len(segs):
                    time.sleep(1)  # 段间间隔，护免费档限流
            (outdir / "manifest.txt").write_text(
                "\n".join(f"file '{n}'" for n in manifest) + "\n",
                encoding="utf-8")
            print(f"[ok] 共 {len(segs)} 段，清单 {outdir / 'manifest.txt'}，"
                  f"合并：ffmpeg -f concat -safe 0 -i {outdir}/manifest.txt "
                  f"-c copy full.{args.format}")
            return 0

        text = read_file(args.file) if args.file else (args.text or "").strip()
        if text is None:
            return 2
        if not text:
            print("[缺] 没有文本：给位置参数或 --file。", file=sys.stderr)
            return 2
        status, audio = synth(key, text, voice, args.format, args.timeout)
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(audio)
        print(f"[ok] HTTP {status}，{len(audio)} 字节 → {out}")
        return 0
    except urllib.error.HTTPError as e:
        return fail_http(e)
    except Exception as e:
        print(f"[失败] {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
