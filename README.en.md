# fish-tts-free: Free Fish Audio Voice-Over

[简体中文](README.md) | [English](README.en.md) | [日本語](README.ja.md)

Fish Audio's flagship S3 Pro model has a free tier, `s3-pro-free`: per the official announcement, the same model can be called for $0, without a payment card, even when the API balance is zero (verified with this project's account on 2026-12-13; vendor policy and per-account availability can change and are not guaranteed — run `--probe` before batch work). **Limited-time offer: the official notice says it is free through 2026-12-31.** It is not permanently free. The skill probes availability first and reports honestly when the window closes.

The skill guides an agent through registration and API use. You only need to help with sign-in.

Install:

```bash
npx skills add erick-hj010/fish-tts-free
```

After installation, tell your agent: “Use the fish-tts-free skill to register with Fish and create a key. Probe the service first, then make a short sample for me.”

You can also clone it directly: `git clone https://github.com/erick-hj010/fish-tts-free`

Verified on 2026-12-13: probe returned HTTP 200; a Chinese sentence with the `[温柔地]` tag produced an MP3 of 54,752 bytes and 3.42 seconds. Registration requires a browser. The headed-browser skill (`agent-headed-browser`) is more reliable for opening a real window. Longer scripts can be handled by a Claude shell sub-agent and reviewed by the coordinator.

## Three Common Pitfalls, Explained in the Skill

1. **Put the model name in the HTTP header, not the body.** If `model: s3-pro-free` is misplaced or omitted, the request falls back to the default paid model.
2. **A zero balance does not mean the API is unavailable.** The free tier costs $0; try a small request before judging by the balance.
3. **Web credits and API usage are separate.** Free-plan points on the website and the free API model are not connected.

## What the Skill Covers

- Two registration paths: Google sign-in or email registration, with the agent retrieving and submitting the verification code.
- Creating an API key in the console and storing it in a vault or environment variable, never as plaintext in the repository.
- Calling `POST https://api.fish.audio/v1/tts`, with a runnable script.
- Choosing a voice: how to obtain `reference_id`, and why to make a sample before batch generation.
- Director-style emotion tags: bracketed instructions such as `[温柔地]` and `[laughing]`, plus scoped tags such as `<whisper>…</whisper>` (official documentation checked on 2026-12-13).
- Splitting long Chinese text, pacing batch requests, backing off after 429 responses, and checking saved output.

```bash
python3 scripts/tts.py --probe                    # 先探活免费窗口
python3 scripts/tts.py "要读的文本" -o out.mp3     # 出一段
```

## Time-Limited Offer

`s3-pro-free` is a limited-time free tier announced on 2026-12-02. The official blog says it is free through 2026-12-31, subject to reasonable-use limits. It is not permanently free. The skill explains how to probe availability and respond when the offer ends: for a 402 response, check the header first; if it is correct, treat the free window as ended, report that, and discuss a paid option or another route. Never silently switch to a paid model.

MIT License.
