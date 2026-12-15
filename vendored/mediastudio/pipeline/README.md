# Media Studio Pipeline

Narrated short-video generator built on top of the two apps already installed:

- **VoiceStudio** — local text-to-speech / voice cloning (`127.0.0.1:3900`)
- **Open Generative AI / MuAPI** — image and video models (same MuAPI account and catalog)

Both halves run **in parallel**, then `ffmpeg` composes a Ken Burns slideshow with
the voiceover into a final MP4.

```
             ┌─────────────────────────┐
prompt ────► │ narration + shot prompts│
             └───────────┬─────────────┘
                         │
          ┌──────────────┴──────────────┐
          ▼                             ▼
   VoiceStudio TTS               MuAPI image generation
   (local, free)                 (Open Generative AI catalog)
          └──────────────┬──────────────┘
                         ▼
                 ffmpeg composition
                         ▼
                  final-narrated.mp4
```

## Prerequisites

- VoiceStudio running (its local API on port 3900) — local and free
- `ffmpeg` / `ffprobe` installed (system ffmpeg or VoiceStudio's bundled build)
- Image backend, one of:
  - **Free (default):** Pollinations — no account or key needed
  - **Paid:** MuAPI credits on the account used by Open Generative AI
    - check: `GET https://api.muapi.ai/api/v1/account/balance`
    - top up: https://muapi.ai/topup

## Free mode (no credits needed)

`--provider auto` (the default) checks the MuAPI balance and automatically
switches to the keyless **Pollinations** image API when the balance is zero.
Narration is local (VoiceStudio), composition is local (ffmpeg), so the whole
pipeline costs **$0**.

```bash
python3 pipeline/run_pipeline.py --provider pollinations ...
```

Limitations of the free tier:

- 1 image per 45 seconds per IP (the pipeline spaces requests automatically)
- A small `pollinations.ai` watermark in the corner of each image
- A free Pollinations API key from https://enter.pollinations.ai removes the
  rate limit; set `POLLINATIONS_TOKEN` (or tell the assistant) to use it later

Use `--provider muapi` to force the paid MuAPI backend once credits are added.

## Quick start

```bash
python3 pipeline/run_pipeline.py \
  --prompt "A lonely lighthouse at dusk" \
  --narration "At the edge of the world, a lighthouse keeps its watch. Every night, its beam cuts through the dark, a promise to everyone still at sea." \
  --shots "wide cinematic shot of a lighthouse on a cliff at dusk, crashing waves, moody sky" \
  --shots "close-up of the lamp turning, warm golden light, ocean spray in the air" \
  --shots "a small boat approaching the harbor, lighthouse beam in the distance, blue hour" \
  --slug lighthouse
```

The script prints a JSON summary and writes:

```
mediastudio/
├── runs/<timestamp>-<slug>/
│   ├── spec.json        # prompts, voice, model, balance
│   ├── result.json      # final summary
│   └── assets/          # narration.wav, shot-01.jpg, ...
└── outputs/<timestamp>-<slug>.mp4
```

## Options

| Flag | Default | Description |
|---|---|---|
| `--narration` | required | Voiceover text |
| `--shots` | required | Visual prompt, repeat for each shot |
| `--shots-file` | — | One visual prompt per line |
| `--prompt` | `""` | Original prompt, saved as metadata |
| `--model` | `flux-schnell` | `flux-schnell`, `flux-dev`, `seedream-5.0-flash`, `nano-banana`, `qwen-image` |
| `--image-width/height` | `1024x576` | Image size (flux models) |
| `--aspect-ratio` | `16:9` | Used by seedream/nano-banana/qwen |
| `--voice` | `a8de0f76` | VoiceStudio profile id ("Female - Warm") |
| `--language` | `en` | TTS language code |
| `--steps` | `16` | TTS diffusion steps (8 draft / 16 balanced / 32 quality) |
| `--width/height/fps` | `1280x720x30` | Output video format |
| `--skip-balance-check` | off | For zero-cost endpoints only |
| `--provider` | `auto` | `auto`, `muapi`, or `pollinations` (free) |
| `--seed` | random | Pollinations seed for reproducible images |

## Composition only

```bash
python3 compose.py --audio narration.wav \
  --images shot-01.jpg shot-02.jpg shot-03.jpg \
  --output final.mp4
```

`compose.py` picks `libx264` when available; on Fedora's stock ffmpeg it falls
back to `libopenh264`, or you can point it at another build:

```bash
FFMPEG=/path/to/ffmpeg python3 compose.py ...
```

## Notes

- MuAPI has no free image/video generation models; a 0.00 USD balance fails with
  `HTTP 402 INSUFFICIENT_CREDITS`. `flux-schnell` is the cheapest option here,
  but the Pollinations free tier is the zero-cost default.
- VoiceStudio work is local and free; generation speed depends on CPU/GPU
  (this machine uses CPU, roughly 20–30 s for a short line once the model is loaded).
- The Open Generative AI desktop app is the UI for the same MuAPI account. The
  pipeline calls MuAPI directly, which is the reliable automation path; the app
  can still be used to preview or fine-tune generations.
- Keep API keys private. The pipeline reads the MuAPI key from `MUAPI_API_KEY`
  or from the OpenCode `muapi` MCP config; it never prints it.
