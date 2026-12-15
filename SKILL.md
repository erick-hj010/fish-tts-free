---
name: fish-tts-free
description: Fish Audio s3-pro-free 免费配音 TTS——注册流＋API 调用，写给智能体一步步落地。Use when the owner wants free Chinese/multilingual text-to-speech voice-over, narration, or character voice lines (mp3) without paying or binding a card; when registering a Fish Audio (Fish Speech) account and creating an API key; or when calling POST api.fish.audio/v1/tts with the s3-pro-free model. 模型名必须放 HTTP header、余额为 0 照样能调、网页 credits 与 API 是两套账——三处最容易栽。限时免费窗口（官方至 2026-12-31），不承诺永久免费；不批量注册、不转售额度。
---

# fish-tts-free：免费配音注册流＋调用

你是安装了这个技能的智能体。这份文件写给你：
主人要免费配音，你负责注册、建 key、调用、出音频，
主人只在登录配合（扫码/确认）时出现。
下面流程按已实测过的路径写，界面字段以你打开时的现行页面为准，
对不上就按页面实际走并回报差异。

## 先说清三笔账，别混

1. **API 免费模型 `s3-pro-free`**：与付费旗舰 s3-pro 同一个模型，
   按官方公告 $0、免绑卡、API 余额为 0 也可调用（2026-12-13 实测；政策/账号可用性可能变，先探活）。
   不要凭余额为 0 判断不可用——先小调用探活再下结论。
2. **网页端 Free 套餐 credits**：网页版试听/生成用的点数，
   与 API 是两套账、互不相通。网页 credits 用完不影响 API，
   API 免费也不给网页充值。
3. **付费模型 s3-pro**：按量计费。模型名放错位置或漏放，
   请求会落到默认付费模型——余额为 0 时报 402，
   有余额时直接扣钱。这是全技能最要紧的一条必查项。

**时效口径（诚实标注）**：s3-pro-free 是限时免费窗口，
2026-12-02 随 S3 Pro 发布，官方博客写明免费至 2026-12-31，
且有合理使用（fair-use）限制、无企业级保障。
不要向主人承诺永久免费。每次批量调用前先探活：
发一句短文本，通了再跑批量；报 402 或模型不存在，
就是窗口结束或口径变了，如实报主人，
再谈付费或换通道，不许悄悄切付费模型继续跑。

## 第一步：注册流（主人配合登录，你办其余）

已有账号和 key 就跳到第二步。没有，按下面走，
两条路选一条，先问主人偏好、给推荐：

注册要在浏览器里完成：你有可用浏览器工具就自己操作；
没有、或环境是无桌面服务器，先装有头浏览器技能
（agent-headed-browser）再开真窗口，或请主人在他本地浏览器
完成注册、你接手建 key 之后的事。不要在无头/机房环境硬撞验证墙。

**路 A：Google 登录**（推荐，快）
1. 打开 fish.audio，点登录/注册，选 Google 登录。
2. 用主人指定的 Google 账号完成授权；
   需要扫码、二次验证时喊主人配合，其余你点。
3. 登录成功进控制台即完成注册。

**路 B：邮箱注册**
1. 打开 fish.audio 注册页，填主人给的邮箱；
   密码由主人自设并存进他自己的密码管理器，
   你不生成、不保管、不记录他的账号密码。
2. 验证码发到邮箱后：你有主人邮箱的读取权限且他预授权过，
   就取码提交；没有权限，就请主人把验证码转交给你，
   你填入提交。不要用一次性公共临时邮箱注册长期账号，
   找回与风控都会出问题。
3. 验证通过进控制台。

注册纪律：

- 只注册主人点名的账号，不批量注册、不养号；
  撞人机验证或环境异常墙，先停下报主人，
  换出口/换有头浏览器再试，不硬撞。
- 账号密码与 key 不进聊天、不进记忆、不进普通文档。

**建 API key**：登录后进控制台的 API Keys 页
（fish.audio/app/api-keys），新建一个 key，
起名标明用途。key 只出现一次，立刻存好：
优先系统安全存储；没有就存项目外的凭据文件
`~/.config/fish-tts-free/key` 并设 `0600` 权限
（脚本会自动读它，解决子 shell 里 export 不持久的问题），
或环境变量 `FISH_API_KEY`（脚本兼容别名 `FISH_AUDIO_API_KEY`，
值带 `Bearer ` 前缀会自动剥掉）。
控制台弹出明文 key 的画面不许截图留盘。
存好后用第二步的探活验证 key 能用，再报主人完成。

## 第二步：调用（模型名在 header，必查项）

```bash
curl -X POST https://api.fish.audio/v1/tts \
  -H "Authorization: Bearer $FISH_API_KEY" \
  -H "Content-Type: application/json" \
  -H "model: s3-pro-free" \
  -d '{"text": "[温柔地]你好，今天也要好好吃饭。", "format": "mp3"}' \
  --output out.mp3
```

逐项核对，缺一不可：

- **`model: s3-pro-free` 在 HTTP header，不在 body。**
  写进 body 等于没写，落默认付费模型。
- 不带 `latency: "low"`——免费档不支持低延迟模式，
  带了可能报错或降级；默认延迟即可。
- 返回 200 直接是音频字节，不是 JSON；
  把响应体存成文件就是 mp3。
- 报错先看状态码：401 查 key；402 先查 header 模型名，
  确认无误再判免费窗口结束；400 查声线 id 与标签写法；
  429 是限流，降速退避。

本技能附脚本，日常调用优先用它（header 已写死，不会放错）：

```bash
python3 "$SKILL_DIR/scripts/tts.py" --probe          # 整批开工前探活一次即可
python3 "$SKILL_DIR/scripts/tts.py" "要读的文本" -o out.mp3
python3 "$SKILL_DIR/scripts/tts.py" --file script.txt --voice <reference_id> -o out.mp3
python3 "$SKILL_DIR/scripts/tts.py" --batch script.txt --outdir parts/  # 长文本安全分段
```

日常优先用脚本，少手拼 curl 的 JSON 引号；
脚本校验响应真是音频才落盘，429/5xx 自动退避重试；
跨主机重定向会先剥离 `Authorization` 头，key 不随重定向出境。
`--probe` 只单独用，与 text / `--file` / `--batch` 同给会报错。

## 第三步：选声线

- 不填声线用默认声线，先出小样给主人听，
  他点头再批量——声线好不好听归主人判。
- 指定声线传 `reference_id`：在 fish.audio 声线库
  （Voice Library）挑中声线，打开它的页面，
  URL 里 `fish.audio/m/<id>` 的那串 id 就是 reference_id；
  自己克隆的声线同理，在控制台声线页复制 model id。
- 同一批配音固定同一个 reference_id，
  换声线等于换人，中途不换。

## 第四步：导演台情绪标签（2026-12-13 查官方文档核实）

S3 Pro 用方括号自然语言指令，写在文本里、作用于其后的话，
不限固定词表，像给配音演员说戏一样写：

- 情绪：`[happy]`、`[sad]`、`[excited]`、`[温柔地]`、`[压低声音]`
- 声音事件：`[laughing]`、`[sighing]`、`[gasp]`、`[whispering]`
- 停顿重音：`[break]` 短停顿、`[long-break]` 长停顿、`[emphasis]` 重音
  （方括号停顿是自然语言提示、非固定保留关键字，效果以听感为准）
- 局部作用域标签（只作用于包住的词）：
  `<whisper>…</whisper>`、`<emphasis>…</emphasis>`、
  `<soft>…</soft>`、`<fast>…</fast>`、`<slow>…</slow>`、
  `<stress>…</stress>`、`<forceful>…</forceful>`

用法规矩：

- 标签放在语气要变的那一点，句首定调、句中转折。
- 一句里标签别堆太多，一两个说清意图；
  堆满了模型反而抓不住重点。
- 旧 S1 的圆括号标签 `(happy)` 在 S3 不生效、会被当文本，
  旧稿子先把圆括号换成方括号。
- 出小样时同一句出两版标签密度给主人选，
  定版后整批按同一口径。

## 第五步：长文本与批量

- 中文长文本按句/段切分逐段调，每段一两百字上下，
  段间留自然停顿；切分点落在句号、段落处，不切在词中间。
- 批量串行或低并发跑，段间稍作间隔；
  429 就退避重试（间隔翻倍），连败三次停手报主人，
  不猛打接口——免费档有合理使用限制，刷爆了整号受影响。
- 批量别并发共用同一个 `--outdir`：撞上另一批文件脚本会报错拒绝
  混批（不覆盖），换新目录重跑即可。
- 每段产物落盘命名带序号，跑完核对段数与文件数，
  抽听首尾段（或报时长与文件大小给主人耳审）；
  你听不见声音就不许说「听着没问题」，只报测量结果。
- 合并长音频用 ffmpeg concat，合并后核对总时长
  与各段之和大致对得上。

## 边界

- 只用主人自己的账号与 key；不批量注册、不转售额度、
  不拿免费窗口跑与主人无关的量。
- 免费档无企业级 ZDR（零数据留存）保障：
  涉密、敏感隐私文本不许送 s3-pro-free 合成，
  这类内容先报主人，由他定走付费企业档还是本地 TTS。
- 克隆声线只用主人有权使用的声音素材；
  真人声线克隆先经本人同意。
- 免费窗口结束或口径变化，第一时间报主人并给备选
  （付费 s3-pro、其他 TTS 通道），不擅自切付费。
