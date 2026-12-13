# fish-tts-free：Fish Audio 免费配音

[简体中文](README.md) | [English](README.en.md) | [日本語](README.ja.md)

Fish Audio 旗舰模型 S3 Pro 的免费档 `s3-pro-free`：
按官方公告，同一个模型 $0、免绑卡、API 余额为 0 也可调用
（2026-12-13 本仓账号探活实测通过；厂商政策与各账号可用性
可能变化，不构成保证，先 `--probe` 再批量）。
**限时窗口：官方写明免费至 2026-12-31**，不是永久免费，
技能里探活先行、窗口关了如实汇报。
这个技能把注册流和调用写给智能体一步步落地，
你只在登录配合时出现。

安装：

```bash
npx skills add erick-hj010/fish-tts-free
```

装好后对智能体说一句：「用 fish-tts-free 技能，
帮我注册 Fish、建好 key，先探活再给我出一段小样。」

也可以直接克隆：`git clone https://github.com/erick-hj010/fish-tts-free`

实测（2026-12-13）：探活 HTTP 200；
一句中文带 `[温柔地]` 标签出 mp3，54752 字节、3.42 秒。
注册环节需要浏览器，配有头浏览器技能（agent-headed-browser）
开真窗口更稳；批量长稿可派克劳德壳子小弟跑、总管验收。

## 三个最容易栽的坑，技能里逐项写清

1. **模型名放 HTTP header，不放 body。**
   `model: s3-pro-free` 放错或漏放，请求落默认付费模型。
2. **余额为 0 不等于不能用。** 按官方口径免费档 $0 调用（2026-12-13 实测），
   别凭余额判死，先小调用探活。
3. **网页 credits 与 API 是两套账。**
   网页 Free 套餐点数和 API 免费模型互不相通，别混。

## 技能内容

- 注册流两条路：Google 登录 / 邮箱注册，验证码智能体取码提交
- 控制台建 API key，存保险库/环境变量，不落明文
- 调用：`POST https://api.fish.audio/v1/tts`，附可运行脚本
- 选声线：`reference_id` 怎么拿，先小样后批量
- 导演台情绪标签：`[温柔地]`、`[laughing]`、`<whisper>…</whisper>`
  等方括号指令与局部标签（2026-12-13 查官方文档核实）
- 中文长文本分段、批量节奏、429 退避、落盘核对

```bash
python3 scripts/tts.py --probe                    # 先探活免费窗口
python3 scripts/tts.py "要读的文本" -o out.mp3     # 出一段
```

## 时效口径

`s3-pro-free` 是限时免费窗口：2026-12-02 发布，
官方博客写明免费至 2026-12-31，有合理使用限制。
不是永久免费——技能里写了探活与窗口结束时的处理：
报 402 先查 header，确认无误即窗口结束，
如实汇报再谈付费或换通道，不悄悄切付费模型。

MIT 许可。
