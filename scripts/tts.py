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
import http.client
import json
import os
import re
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ENDPOINT = "https://api.fish.audio/v1/tts"
MODEL = "s3-pro-free"


class _StripAuthRedirectHandler(urllib.request.HTTPRedirectHandler):
    """跨主机（或 https 降级 http）重定向时剥离 Authorization。

    urllib 默认把请求头原样复制到重定向目标，跨主机等于把 key
    送给第三方；剥离后照常跟随，同主机重定向不受影响。
    """

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is None:
            return None
        old = urllib.parse.urlsplit(req.full_url)
        target = urllib.parse.urlsplit(newurl)
        if (target.hostname or "").lower() != (old.hostname or "").lower() or (
                old.scheme == "https" and target.scheme != "https"):
            for store in (new.headers, new.unredirected_hdrs):
                for name in [k for k in store if k.lower() == "authorization"]:
                    del store[name]
        return new


_OPENER = urllib.request.build_opener(_StripAuthRedirectHandler)


def load_key():
    for name in ("FISH_API_KEY", "FISH_AUDIO_API_KEY"):
        val = os.environ.get(name, "").strip()
        if val:
            return val.removeprefix("Bearer ").strip()
    p = Path.home() / ".config" / "fish-tts-free" / "key"
    if p.exists():
        if os.name == "posix" and p.stat().st_mode & 0o077:
            raise PermissionError(
                f"key 文件权限过宽：{p}（组/其他用户可读），请 chmod 600 后重试")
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
    with _OPENER.open(req, timeout=timeout) as resp:
        ctype = resp.headers.get("Content-Type", "").partition(";")[0].strip().lower()
        if resp.status != 200 or not (ctype.startswith("audio/") or ctype in (
                "application/octet-stream", "application/ogg")):
            raise ValueError(
                f"响应不是音频（HTTP {resp.status}，Content-Type={ctype or '未知'}）")
        # 整读走严格路径：Content-Length 对不上时 IncompleteRead 抛错，
        # 截断的音频绝不当成功落盘。
        audio = resp.read()
        if not audio:
            raise ValueError("响应不是音频（音频为空）")
        return resp.status, audio


def synth(key, text, voice=None, fmt="mp3", timeout=120):
    """429、部分 5xx 与传输异常指数退避重试，连败 3 次再停；
    非音频响应等不可恢复错误立即上抛，不重复发送。"""
    last = None
    for attempt in range(3):
        try:
            return synth_once(key, text, voice, fmt, timeout)
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or attempt == 2:
                raise
            if e.headers and e.headers.get("Retry-After"):
                raise
            e.close()  # 重试中间的错误响应及时关连接；上抛路径留给 fail_http 读正文
            last = e
        except (OSError, http.client.IncompleteRead) as e:
            last = e
            if attempt == 2:
                raise
        time.sleep(2 ** attempt * 2)
    raise last


_TAG_RE = re.compile(
    r"<(?P<close>/)?(?P<name>[A-Za-z][\w:-]*)(?:\s[^<>]*?)?(?P<self>/)?>")


def _markup_balanced(text):
    """方括号计数配平 + 尖括号标签按名配对（普通 `<` 比较号不算标签）。"""
    if text.count("[") != text.count("]"):
        return False
    stack = []
    for m in _TAG_RE.finditer(text):
        if m.group("close"):
            if not stack or stack.pop() != m.group("name"):
                return False
        elif not m.group("self"):
            stack.append(m.group("name"))
    return not stack


def extract_voice_id(voice):
    """从 fish.audio/m/<id> 链接提取 reference_id；非链接原样返回。"""
    if "fish.audio/m/" not in voice:
        return voice
    tail = voice.split("fish.audio/m/", 1)[1]
    voice_id = re.split(r"[/?#]", tail, maxsplit=1)[0].strip()
    if not voice_id:
        raise ValueError("链接里没有 reference_id")
    return voice_id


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
        if _markup_balanced(buf):
            fixed.append(buf)
            buf = ""
    if buf:
        raise ValueError("标签未闭合或标签名称不匹配，请检查后重试")
    for index, segment in enumerate(fixed, 1):
        if len(segment) > limit:
            raise ValueError(
                f"第 {index} 段 {len(segment)} 字符超过上限 {limit}："
                "单句过长或标签未闭合，请在标签外手动断句后重试")
    return fixed


def fail_http(e):
    try:
        # 限读：2001 字节保证中文详情也能凑满 500 字符，不整读超大错误体
        detail = e.read(2001).decode("utf-8", "replace")[:500]
    except Exception:
        detail = ""
    retry_after = e.headers.get("Retry-After") if e.headers else None
    e.close()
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
    if retry_after:
        if e.code == 429:
            hint = ("触发限流：服务端要求等待后再跑，本次未重试；"
                    "降低调用频率，不要并发猛打。")
        hint += f" 服务端要求等待 Retry-After={retry_after}。"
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

    if sum(x is not None for x in (args.text, args.file, args.batch)) > 1:
        print("[缺] text / --file / --batch 只能给一个。", file=sys.stderr)
        return 2
    if args.probe and any(
            x is not None for x in (args.text, args.file, args.batch)):
        print("[缺] --probe 不能与 text / --file / --batch 同用。",
              file=sys.stderr)
        return 2

    if args.timeout <= 0:
        ap.error("--timeout 必须为正数")
    try:
        key = load_key()
    except (OSError, UnicodeError) as e:
        print(f"[缺] 读不了 key：{e}", file=sys.stderr)
        return 2
    if not key:
        print("[缺] 没找到 key：设环境变量 FISH_API_KEY，"
              "或把 key 放 ~/.config/fish-tts-free/key（0600）。"
              "注册与建 key 见 SKILL.md 第一步。", file=sys.stderr)
        return 2

    voice = args.voice
    if voice:
        try:
            extracted = extract_voice_id(voice)
        except ValueError as e:
            print(f"[缺] --voice {e}，请给完整的声线链接或 reference_id。",
                  file=sys.stderr)
            return 2
        if extracted != voice:
            voice = extracted
            print(f"[提示] 已从链接提取 reference_id：{voice}",
                  file=sys.stderr)

    def read_file(path):
        try:
            return Path(path).read_text(encoding="utf-8").strip()
        except (OSError, UnicodeError) as e:
            print(f"[缺] 读不了文件 {path}（须 UTF-8 编码）：{e}", file=sys.stderr)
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
            try:
                segs = split_segments(text)
            except ValueError as e:
                print(f"[缺] 分段失败：{e}", file=sys.stderr)
                return 2
            if not segs:
                print("[缺] 文件里没有可合成的文本。", file=sys.stderr)
                return 2
            outdir = Path(args.outdir)
            outdir.mkdir(parents=True, exist_ok=True)
            if (outdir / "manifest.txt").exists() or any(
                    (outdir / f"{i:03d}.{args.format}").exists()
                    for i in range(1, len(segs) + 1)):
                print("[失败] 目标目录已有同名批次文件（旧清单/分段），"
                      "拒绝混批覆盖；请换新的 --outdir。", file=sys.stderr)
                return 2
            try:
                manifest = []
                for i, seg in enumerate(segs, 1):
                    status, audio = synth(key, seg, voice, args.format, args.timeout)
                    name = f"{i:03d}.{args.format}"
                    with (outdir / name).open("xb") as output:
                        output.write(audio)
                    manifest.append(name)
                    print(f"[ok] {i}/{len(segs)} HTTP {status} "
                          f"{len(audio)} 字节 → {outdir / name}")
                    if i < len(segs):
                        time.sleep(1)  # 段间间隔，护免费档限流
                with (outdir / "manifest.txt").open("x", encoding="utf-8") as output:
                    output.writelines(f"file '{n}'\n" for n in manifest)
                print(f"[ok] 共 {len(segs)} 段，清单 {outdir / 'manifest.txt'}，"
                      f"合并：ffmpeg -f concat -safe 0 -i {outdir}/manifest.txt "
                      f"-c copy full.{args.format}")
                return 0
            except FileExistsError:
                # 并发同目录竞态：独占创建撞上另一批的文件，只报错不覆盖、不加锁
                print("[失败] 目标目录已有同名批次文件（可能有另一批正在跑），"
                      "拒绝混批覆盖；请换新的 --outdir。", file=sys.stderr)
                return 2

        text = read_file(args.file) if args.file else (args.text or "").strip()
        if text is None:
            return 2
        if not text:
            print("[缺] 没有文本：给位置参数或 --file。", file=sys.stderr)
            return 2
        status, audio = synth(key, text, voice, args.format, args.timeout)
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        # 原子落盘：先写同目录临时文件再替换，写一半失败不毁已有成品
        fd, tmp = tempfile.mkstemp(dir=out.parent, prefix=".tts-", suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(audio)
            os.replace(tmp, out)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
        print(f"[ok] HTTP {status}，{len(audio)} 字节 → {out}")
        return 0
    except urllib.error.HTTPError as e:
        return fail_http(e)
    except Exception as e:
        print(f"[失败] {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
