#!/usr/bin/env python3
"""Automated narrated-video pipeline.

VoiceStudio (local TTS) + MuAPI / Open Generative AI (image generation) run in
parallel, then ffmpeg composes a final MP4.

Example:
    python3 run_pipeline.py \
        --prompt "A lonely lighthouse at dusk" \
        --narration "At the edge of the world, a lighthouse keeps its watch." \
        --shots "wide shot of a lighthouse on a cliff at dusk, cinematic" \
        --shots "close-up of the lamp turning, warm light, ocean spray" \
        --slug lighthouse
"""

import argparse
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
VOICE_BASE = "http://127.0.0.1:3900"
MUAPI_BASE = "https://api.muapi.ai"
DEFAULT_VOICE = "a8de0f76"  # VoiceStudio design voice "Female - Warm"
DEFAULT_LANGUAGE = "en"
DEFAULT_MODEL = "flux-schnell"

# model id -> (MuAPI endpoint, sizing field)
IMAGE_MODELS = {
    "flux-schnell": ("flux-schnell-image", "wh"),
    "flux-dev": ("flux-dev-image", "wh"),
    "seedream-5.0-flash": ("seedream-5.0-flash", "ar"),
    "nano-banana": ("nano-banana", "ar"),
    "qwen-image": ("qwen-image", "ar"),
}

POLLINATIONS_BASE = "https://image.pollinations.ai/prompt"
_POLLINATIONS_LOCK = threading.Lock()
_POLLINATIONS_LAST = 0.0


class PipelineError(RuntimeError):
    pass


def log(stage, **fields):
    print(json.dumps({"stage": stage, **fields}), file=sys.stderr, flush=True)


def slugify(value):
    value = re.sub(r"[^a-zA-Z0-9]+", "-", value or "").strip("-").lower()
    return value[:48] or "media"


def read_muapi_key():
    key = os.environ.get("MUAPI_API_KEY", "").strip()
    if key:
        return key
    config = Path.home() / ".config" / "opencode" / "opencode.json"
    try:
        data = json.loads(config.read_text(encoding="utf-8"))
        servers = data.get("mcp", {}).get("servers", {})
        auth = servers.get("muapi", {}).get("headers", {}).get("Authorization", "")
        if auth.lower().startswith("bearer "):
            return auth[7:].strip()
    except (OSError, ValueError):
        pass
    raise PipelineError(
        "MuAPI key not found. Set MUAPI_API_KEY or add the muapi MCP server to OpenCode."
    )


def http_json(method, url, payload=None, key=None, timeout=120):
    data = None
    headers = {"User-Agent": "mediastudio/1.0"}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if key:
        headers["x-api-key"] = key
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            return json.loads(raw.decode("utf-8")) if raw else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        detail = raw[:600]
        try:
            obj = json.loads(raw)
            err = obj.get("detail", obj.get("error", obj))
            detail = json.dumps(err)[:600]
        except ValueError:
            pass
        raise PipelineError(f"HTTP {exc.code} from {url}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise PipelineError(f"network error for {url}: {exc.reason}") from exc


def http_bytes(url, key=None, timeout=300):
    headers = {"User-Agent": "mediastudio/1.0"}
    if key:
        headers["x-api-key"] = key
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read(), resp.headers.get_content_type(), resp.geturl()
    except urllib.error.HTTPError as exc:
        raise PipelineError(f"HTTP {exc.code} downloading {url}") from exc
    except urllib.error.URLError as exc:
        raise PipelineError(f"network error downloading {url}: {exc.reason}") from exc


def check_voice():
    info = http_json("GET", f"{VOICE_BASE}/health", timeout=15)
    if info.get("status") != "ok":
        raise PipelineError(f"VoiceStudio is not ready: {info}")
    return info


def account_balance(key):
    try:
        return http_json("GET", f"{MUAPI_BASE}/api/v1/account/balance", key=key, timeout=20)
    except PipelineError:
        return None


def tts(text, out_path, language, voice, steps, timeout=1800):
    boundary = f"----mediastudio{uuid.uuid4().hex}"
    fields = {
        "text": text,
        "language": language,
        "profile_id": voice,
        "num_step": str(steps),
        "stream": "false",
        "wav_bits": "16",
        "paragraph_gap_ms": "0",
    }
    body = []
    for name, value in fields.items():
        body.append(
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{name}"\r\n\r\n'
            f"{value}\r\n"
        )
    body.append(f"--{boundary}--\r\n")
    payload = "".join(body).encode("utf-8")

    req = urllib.request.Request(
        f"{VOICE_BASE}/generate",
        data=payload,
        headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "User-Agent": "mediastudio/1.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            ctype = resp.headers.get_content_type()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:800]
        raise PipelineError(f"VoiceStudio TTS failed (HTTP {exc.code}): {detail}") from exc
    except urllib.error.URLError as exc:
        raise PipelineError(f"VoiceStudio TTS network error: {exc.reason}") from exc

    out_path = Path(out_path)
    if raw[:4] == b"RIFF" or ctype.startswith("audio/"):
        out_path.write_bytes(raw)
        return str(out_path)

    try:
        obj = json.loads(raw.decode("utf-8"))
    except ValueError as exc:
        raise PipelineError("VoiceStudio returned an unknown TTS response") from exc

    audio_id = obj.get("audio_id") or obj.get("id")
    if audio_id:
        data, _, _ = http_bytes(f"{VOICE_BASE}/audio/{audio_id}.wav")
        out_path.write_bytes(data)
        return str(out_path)
    raise PipelineError(f"VoiceStudio TTS error: {json.dumps(obj)[:800]}")


def build_image_payload(model, prompt, width, height, aspect_ratio):
    if model not in IMAGE_MODELS:
        raise PipelineError(
            f"unsupported model '{model}'; choose one of: {', '.join(IMAGE_MODELS)}"
        )
    _, sizing = IMAGE_MODELS[model]
    if sizing == "wh":
        return {"prompt": prompt, "width": width, "height": height}
    return {"prompt": prompt, "aspect_ratio": aspect_ratio}


def generate_image(key, model, prompt, width, height, aspect_ratio, out_base, timeout=900):
    endpoint, _ = IMAGE_MODELS[model]
    payload = build_image_payload(model, prompt, width, height, aspect_ratio)
    log("image_submit", model=model, prompt=prompt[:120])
    submit = http_json(
        "POST", f"{MUAPI_BASE}/api/v1/{endpoint}", payload, key=key, timeout=120
    )
    request_id = submit.get("request_id") or submit.get("id")
    if not request_id:
        raise PipelineError(f"MuAPI image submission returned no request id: {submit}")

    deadline = time.time() + timeout
    status = str(submit.get("status", "")).lower()
    result = submit
    while True:
        if status in ("completed", "succeeded", "success"):
            outputs = result.get("outputs") or []
            url = (outputs[0] if outputs else result.get("url"))
            if not url:
                raise PipelineError(f"MuAPI returned no output URL: {result}")
            data, ctype, final_url = http_bytes(url)
            if not data:
                raise PipelineError("MuAPI returned an empty image")
            ext = mimetypes.guess_extension((ctype or "").split(";")[0]) or ""
            if ext in ("", ".jpe"):
                ext = Path(urllib.parse.urlparse(final_url).path).suffix or ".jpg"
                if ext == ".jpe":
                    ext = ".jpg"
            out_path = Path(str(out_base) + ext)
            out_path.write_bytes(data)
            log("image_done", prompt=prompt[:120], file=out_path.name)
            return str(out_path)
        if status in ("failed", "error", "cancelled", "canceled"):
            raise PipelineError(f"MuAPI image failed: {json.dumps(result)[:800]}")
        if time.time() > deadline:
            raise PipelineError(f"MuAPI image timed out: request {request_id}")
        time.sleep(2.5)
        result = http_json(
            "GET", f"{MUAPI_BASE}/api/v1/predictions/{request_id}/result",
            key=key, timeout=60,
        )
        status = str(result.get("status", "")).lower()


def generate_pollinations(prompt, width, height, out_base, seed,
                          min_interval=45.0, max_attempts=4):
    """Keyless Pollinations image generation (free tier: 1 image / 45 s / IP).

    The free tier adds a small pollinations.ai watermark; a Pollinations API
    key removes the rate limit and watermark.
    """
    global _POLLINATIONS_LAST
    query = urllib.parse.urlencode({
        "width": width,
        "height": height,
        "model": "flux",
        "seed": seed,
        "nologo": "true",
    })
    url = f"{POLLINATIONS_BASE}/{urllib.parse.quote(prompt, safe='')}?{query}"

    for attempt in range(1, max_attempts + 1):
        with _POLLINATIONS_LOCK:
            wait = min_interval - (time.time() - _POLLINATIONS_LAST)
            if wait > 0:
                log("pollinations_wait", seconds=round(wait, 1))
                time.sleep(wait)
            _POLLINATIONS_LAST = time.time()

        log("image_submit", provider="pollinations", prompt=prompt[:120], attempt=attempt)
        try:
            data, ctype, _ = http_bytes(url, timeout=240)
            if not data or (not ctype.startswith("image/") and data[:2] != b"\xff\xd8"):
                raise PipelineError(f"Pollinations returned unexpected content ({ctype})")
            out_path = Path(str(out_base) + ".jpg")
            out_path.write_bytes(data)
            log("image_done", provider="pollinations", file=out_path.name)
            return str(out_path)
        except PipelineError as exc:
            message = str(exc)
            if any(code in message for code in ("HTTP 402", "HTTP 429", "HTTP 503")):
                log("pollinations_retry", attempt=attempt, error=message[:300])
                time.sleep(min_interval)
                continue
            raise

    raise PipelineError("Pollinations free-tier rate limit did not clear; "
                        "retry later or add a Pollinations API key")


def audio_duration(path):
    proc = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(path)],
        capture_output=True, text=True,
    )
    if proc.returncode != 0:
        raise PipelineError(f"ffprobe failed for {path}: {proc.stderr[-500:]}")
    return float(proc.stdout.strip())


def compose(audio, images, output, width, height, fps):
    cmd = [
        sys.executable, str(BASE_DIR / "compose.py"),
        "--audio", str(audio),
        "--output", str(output),
        "--width", str(width),
        "--height", str(height),
        "--fps", str(fps),
        "--images", *[str(p) for p in images],
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise PipelineError(f"compose failed:\n{proc.stderr[-3000:]}")
    try:
        return json.loads(proc.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"ok": True, "output": str(output)}


def main():
    ap = argparse.ArgumentParser(description="Narrated video: VoiceStudio + MuAPI + ffmpeg")
    ap.add_argument("--prompt", default="", help="original creative prompt (metadata)")
    ap.add_argument("--narration", required=True, help="voiceover text")
    ap.add_argument("--shots", action="append", default=[],
                    help="visual prompt; repeat for each shot (newlines also split)")
    ap.add_argument("--shots-file", help="file with one visual prompt per line")
    ap.add_argument("--slug", default="", help="output file slug")
    ap.add_argument("--language", default=DEFAULT_LANGUAGE)
    ap.add_argument("--voice", default=DEFAULT_VOICE, help="VoiceStudio profile id")
    ap.add_argument("--steps", type=int, default=16, help="TTS diffusion steps")
    ap.add_argument("--model", default=DEFAULT_MODEL, choices=sorted(IMAGE_MODELS))
    ap.add_argument("--image-width", type=int, default=1024)
    ap.add_argument("--image-height", type=int, default=576)
    ap.add_argument("--aspect-ratio", default="16:9")
    ap.add_argument("--width", type=int, default=1280, help="output video width")
    ap.add_argument("--height", type=int, default=720, help="output video height")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--skip-balance-check", action="store_true")
    ap.add_argument(
        "--provider", choices=["auto", "muapi", "pollinations"], default="auto",
        help="image backend: auto falls back to the free Pollinations tier when "
             "MuAPI credits are zero (default: auto)",
    )
    ap.add_argument("--seed", type=int, default=-1, help="Pollinations seed; -1 = random")
    args = ap.parse_args()

    shots = []
    for chunk in args.shots:
        shots.extend(line.strip() for line in chunk.splitlines() if line.strip())
    if args.shots_file:
        shots.extend(
            line.strip()
            for line in Path(args.shots_file).expanduser().read_text(encoding="utf-8").splitlines()
            if line.strip()
        )
    if not shots:
        raise PipelineError("at least one --shots prompt is required")
    if not args.narration.strip():
        raise PipelineError("--narration must not be empty")

    key = None
    balance = None
    provider = args.provider
    voice = check_voice()

    if provider in ("auto", "muapi"):
        try:
            key = read_muapi_key()
            balance = account_balance(key)
        except PipelineError:
            if provider == "muapi":
                raise
            log("provider_fallback", reason="MuAPI key unavailable", provider="pollinations")
            provider = "pollinations"

    if provider == "muapi":
        if (
            not args.skip_balance_check
            and balance is not None
            and float(balance.get("balance", 0)) <= 0
        ):
            raise PipelineError(
                "MuAPI credit balance is 0.00 USD - add credits at https://muapi.ai/topup, "
                "or omit --provider muapi to use the free Pollinations tier. "
                f"Current balance: {balance.get('balance')} {balance.get('currency', '')}"
            )
    elif provider == "auto":
        if balance is not None and float(balance.get("balance", 0)) > 0:
            provider = "muapi"
        else:
            provider = "pollinations"
            log("provider_fallback", reason="MuAPI balance is zero", provider=provider)

    if provider == "pollinations":
        log("provider", provider="pollinations",
            free_tier="1 image / 45 s / IP, pollinations.ai watermark")

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    slug = slugify(args.slug or args.prompt or args.narration)
    run_dir = BASE_DIR / "runs" / f"{stamp}-{slug}"
    assets_dir = run_dir / "assets"
    assets_dir.mkdir(parents=True, exist_ok=False)
    output_path = BASE_DIR / "outputs" / f"{stamp}-{slug}.mp4"
    output_path.parent.mkdir(parents=True, exist_ok=True)

    spec = {
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "prompt": args.prompt,
        "narration": args.narration,
        "shots": shots,
        "language": args.language,
        "voice": args.voice,
        "model": args.model,
        "provider": provider,
        "engine": voice.get("engine"),
        "device": voice.get("device"),
        "balance_before": balance,
    }
    (run_dir / "spec.json").write_text(json.dumps(spec, indent=2), encoding="utf-8")

    log("start", run_dir=str(run_dir), shots=len(shots), model=args.model,
        provider=provider, balance=(balance or {}).get("balance"))

    started = time.time()
    base_seed = args.seed if args.seed >= 0 else int(time.time()) % 1_000_000
    audio_path = assets_dir / "narration.wav"
    image_paths = []
    errors = []

    with ThreadPoolExecutor(max_workers=len(shots) + 1) as pool:
        audio_future = pool.submit(
            tts, args.narration, audio_path, args.language, args.voice, args.steps
        )
        image_futures = {}
        for i, shot in enumerate(shots):
            if provider == "pollinations":
                future = pool.submit(
                    generate_pollinations, shot,
                    args.image_width, args.image_height,
                    assets_dir / f"shot-{i + 1:02d}", base_seed + i,
                )
            else:
                future = pool.submit(
                    generate_image, key, args.model, shot,
                    args.image_width, args.image_height, args.aspect_ratio,
                    assets_dir / f"shot-{i + 1:02d}",
                )
            image_futures[future] = i

        try:
            audio_result = audio_future.result()
            log("tts_done", file=audio_result, duration_s=round(audio_duration(audio_result), 2))
        except Exception as exc:  # noqa: BLE001
            errors.append(f"TTS: {exc}")

        image_results = {}
        for future in as_completed(image_futures):
            idx = image_futures[future]
            try:
                image_results[idx] = future.result()
            except Exception as exc:  # noqa: BLE001
                errors.append(f"image {idx + 1}: {exc}")

    if errors:
        raise PipelineError("generation failed:\n" + "\n".join(errors))

    image_paths = [image_results[i] for i in range(len(shots))]
    log("assets_ready", images=len(image_paths),
        elapsed_s=round(time.time() - started, 1))

    summary = compose(audio_path, image_paths, output_path, args.width, args.height, args.fps)
    elapsed = time.time() - started
    balance_after = account_balance(key) if provider == "muapi" and key else None
    result = {
        "ok": True,
        "provider": provider,
        "video": str(output_path),
        "audio": str(audio_path),
        "images": image_paths,
        "narration_duration_s": round(audio_duration(audio_path), 2),
        "elapsed_s": round(elapsed, 1),
        "run_dir": str(run_dir),
        "compose": summary,
        "balance_before": (balance or {}).get("balance"),
        "balance_after": (balance_after or {}).get("balance"),
    }
    (run_dir / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except PipelineError as exc:
        print(f"pipeline error: {exc}", file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        sys.exit(130)
