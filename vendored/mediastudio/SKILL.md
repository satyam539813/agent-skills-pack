---
name: Media Studio Pipeline
description: Generate a narrated short video from a user prompt by running VoiceStudio TTS and MuAPI / Open Generative AI image generation in parallel, then composing the result with ffmpeg.
---

# Media Studio Pipeline

Use this skill when the user wants a video, visual story, narrated clip, or any
combined audio+image output from a prompt.

The automation lives in the `pipeline/` folder next to this file
(vendored with this skill in agent-skills-pack; the author's
original copy is at `~/Downloads/mediastudio/`):

- `run_pipeline.py` — runs VoiceStudio TTS and MuAPI image generation in parallel
  and composes the final MP4. This is the default path.
- `compose.py` — composition only (audio + images → MP4).

## Preconditions

1. VoiceStudio must be running. Verify with the `voicestudio.check_health` tool
   (device can be CPU; generation just takes longer).
2. MuAPI is connected as the `muapi` MCP server — this is the engine behind the
   Open Generative AI desktop app and uses the same models/credits.
3. Check credits with `muapi.muapi_account_balance`. If the balance is `0`,
   do **not** stop — the pipeline falls back automatically to the free
   **Pollinations** image backend (`--provider auto`). Just note in the final
   report that the free tier was used (45 s/image, small pollinations.ai
   watermark). A paid top-up (https://muapi.ai/topup) or a free Pollinations
   key (https://enter.pollinations.ai) removes those limits.

## Default workflow

1. Read the user prompt. Write:
   - a **narration** of 2–4 sentences (~10–30 s spoken), matching the user's
     language and tone;
   - **3–5 shot prompts** describing one cinematic beat each, same visual style,
     with explicit lighting, lens and mood details. Keep prompts self-contained.
2. Run the pipeline with a generous timeout. The free tier needs ~45 s per
   image, so allow `(shots × 50 s) + 120 s` — e.g. 300000 ms for 3 shots,
   600000 ms for 6+. Use the shell tool with that `timeout`:

   ```bash
   python3 <this-skill-dir>/pipeline/run_pipeline.py \
     --prompt "<original prompt>" \
     --narration "<narration>" \
     --shots "<shot 1>" \
     --shots "<shot 2>" \
     --shots "<shot 3>" \
     --slug <short-slug>
   ```

   Quote every argument safely. For many/long shots, write them to a temp file
   and use `--shots-file <file>`.
3. The script generates the voiceover and all images concurrently, downloads
   them, and runs ffmpeg. It prints a JSON summary containing `video`, `audio`,
   `images`, `elapsed_s` and `balance_after`.
4. Report the final MP4 path and duration. Offer to adjust the voice, script,
   number of shots, aspect ratio, or model.

### Defaults

- Voice: profile `a8de0f76` ("Female - Warm", young adult, moderate pitch).
  Use `voicestudio.list_voices` to offer other saved profiles.
- Language: `en`. `voicestudio.list_languages` has popular codes; any ISO code works.
- Image model: `--provider auto` picks MuAPI when credits exist, otherwise the
  free Pollinations tier. Paid alternatives via MuAPI: `flux-schnell` (default,
  cheapest), `flux-dev`, `seedream-5.0-flash`, `nano-banana`, `qwen-image`.
- Image size 1024×576, output 1280×720 @ 30 fps, 16:9.

## Other modes / ad-hoc tools

For one-offs, call the MCP tools directly instead of the pipeline:

- Narration only: `voicestudio.generate_speech` (returns `wav_base64` by default;
  download/inspect via the backend instead of dumping base64 into context).
- Image only: `muapi.muapi_image_generate` with a model such as `flux-schnell`.
  If it returns `pending`/`processing`, poll `muapi.muapi_predict_result` with the
  `request_id` until `completed`, then download `outputs[0]`.
- Video clip: `muapi.muapi_video_generate` (expensive/slow; confirm with the user).
- Music/audio: `muapi.muapi_audio_from_text` / `muapi.muapi_audio_create`.
- Lip sync: `muapi.muapi_edit_lipsync` (needs an image URL + audio URL; VoiceStudio
  audio can be uploaded first).
- Voice cloning/design: `voicestudio.clone_voice` / `voicestudio.design_voice`.

## Composition rules

- `compose.py` displays each image for `(narration_duration + 1 s) / N` seconds
  with alternating zoom, fades, and the narration muxed as AAC. Keep N ≥ 2.
- If the user supplies a different final format (vertical 9:16, 1080p), pass
  `--width/--height` to the pipeline; generate images at a matching aspect ratio
  (e.g. `--aspect-ratio 9:16` for seedream/nano-banana).
- Do not add watermarks or claim generated media is real footage.

## Failure handling

- `HTTP 402 INSUFFICIENT_CREDITS` — MuAPI is out of credits. Re-run without
  `--provider muapi` (or with `--provider pollinations`) to use the free tier.
- VoiceStudio `HTTP 403 ... licence` — the model license needs accepting in the
  app's Model Catalogue (`k2-fsa/OmniVoice`).
- VoiceStudio not reachable — ask the user to launch VoiceStudio.
- `no H.264 encoder found` — install x264-enabled ffmpeg or set `FFMPEG=` to
  another binary; `compose.py` already falls back to `libopenh264`.
- Never print the MuAPI key from config or environment.

## Output layout

```
<pipeline-dir>/
├── runs/<timestamp>-<slug>/{spec.json,result.json,assets/}
└── outputs/<timestamp>-<slug>.mp4
```
