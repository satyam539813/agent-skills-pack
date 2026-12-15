#!/usr/bin/env python3
"""Split-load multi-model video orchestration.

One topic in, finished film out — but NO single model does everything:

  1. DIRECTOR  (strong LLM, own fresh session)
       topic -> brief.md + script.json          [decisions only]
  2. COLLECTOR (cheap/fast LLM, own fresh session)
       script.json -> assets.json               [image prompts only]
     collector-fetch (pure code, 0 LLM tokens)
       assets.json -> frames/beat_NN.jpg        [MuAPI or Pollinations]
  3. VOICE     (pure code, 0 LLM tokens)
       script.json -> audio/vo/beat_NN.wav + vo_durations.json
       via the local VoiceStudio REST API (OmniVoice model does the speaking)
  4. BUILDER   (strong coding LLM, own fresh session — or pure code)
       script+assets+durations -> index.html (animation mode)
                                 -> final/film.mp4 (ffmpeg mode)
  5. EVALUATOR (vision-capable LLM, own fresh session)
       code pre-checks (loudness/silence/frames/contact sheet, 0 tokens)
       + film/animation + voice -> qc_report.json scores & verdict.
       Failures route back to the owning stage only (--fix-loops).

Each LLM stage runs as a separate headless `opencode run` session in the
project directory, sees only its input files, and returns a short JSON
summary. Nothing carries chat history between stages: the handoff is
files on disk (script.json / assets.json / vo_durations.json). That is
what keeps per-model context (and therefore per-model tokens) small,
while each stage gets a model matched to its job:
director = strongest (quality), collector = cheapest, builder = strong
coder, voice = local model, no LLM at all.

Iterate cheaply: re-run a single stage with --from-stage, e.g. fix one
beat's voice without paying for a new script or new images:
    python3 orchestrate.py --project-dir ~/agent-projects/<slug> --from-stage voice

Token accounting: each LLM stage parses `opencode run --format json`
usage when the provider reports it, and the final summary prints a
per-role table (best-effort: some providers report no usage, shown as 0).

Usage:
    python3 orchestrate.py --topic "How container ports work" --length 60
    python3 orchestrate.py --topic "..." --dry-run
    cp models.example.json models.json   # then edit the 3 model ids

Models resolve in this order: CLI flag > ORCH_<ROLE>_MODEL env >
models.json (next to this file) > OpenCode default model.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time
import wave
from datetime import datetime
from pathlib import Path

PACK_ROOT = Path(__file__).resolve().parent.parent
ORCH_DIR = Path(__file__).resolve().parent
STAGES = ["director", "collector", "voice", "builder", "evaluator"]


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", text or "").strip("-").lower()
    return slug[:48] or "video"


def resolve_models(args) -> dict[str, str | None]:
    file_models: dict = {}
    mf = Path(args.models_file).expanduser() if args.models_file else ORCH_DIR / "models.json"
    if mf.is_file():
        try:
            file_models = json.loads(mf.read_text())
        except (OSError, ValueError) as exc:
            print(f"WARN could not read {mf}: {exc}", file=sys.stderr)
    env = {"director": os.environ.get("ORCH_DIRECTOR_MODEL"),
           "collector": os.environ.get("ORCH_COLLECTOR_MODEL"),
           "builder": os.environ.get("ORCH_BUILDER_MODEL"),
           "evaluator": os.environ.get("ORCH_EVALUATOR_MODEL")}
    cli = {"director": args.director_model, "collector": args.collector_model,
           "builder": args.builder_model, "evaluator": args.evaluator_model}
    out = {}
    for role in ("director", "collector", "builder", "evaluator"):
        out[role] = cli[role] or env[role] or file_models.get(role) or None
    return out


def print_plan(models: dict, args) -> None:
    def m(role):
        return models.get(role) or "opencode default"
    print("=" * 70)
    print("SPLIT-LOAD PIPELINE — one model per job, files as handoffs")
    print("=" * 70)
    print(f"  1 DIRECTOR   model={m('director'):<45} -> brief.md, script.json")
    print(f"  2 COLLECTOR  model={m('collector'):<45} -> assets.json")
    print(f"     fetch     code (0 LLM tokens)     -> frames/beat_NN.jpg [{args.image_provider}]")
    print(f"  3 VOICE      VoiceStudio/OmniVoice (local code, 0 LLM tokens) -> audio/vo/*.wav + vo_durations.json")
    print(f"  4 BUILDER    model={m('builder'):<45} -> mode={args.builder_mode}")
    print(f"  5 EVALUATOR  model={m('evaluator'):<45} -> qc_report.json scores/verdict")
    print(f"     pre-checks code (loudness/silence/frames/contact sheet, 0 tokens) first")
    print("  Each LLM stage = fresh isolated session, input files only,")
    print("  short JSON summary back. No shared chat history = small contexts.")
    print("=" * 70)


# --------------------------------------------------------------------------
# LLM stages (headless opencode, one fresh session per stage)
# --------------------------------------------------------------------------

def parse_usage(stdout: str) -> dict:
    totals = {"input": 0, "output": 0}
    reported = False

    def walk(obj, seen):
        nonlocal reported
        if id(obj) in seen:
            return
        if isinstance(obj, dict):
            seen.add(id(obj))
            tok = obj.get("tokens")
            if isinstance(tok, dict) and ("input" in tok or "output" in tok):
                try:
                    totals["input"] += int(tok.get("input") or 0)
                    totals["output"] += int(tok.get("output") or 0)
                    reported = True
                except (TypeError, ValueError):
                    pass
            for v in obj.values():
                walk(v, seen)
        elif isinstance(obj, list):
            for v in obj:
                walk(v, seen)

    for line in stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            walk(json.loads(line), set())
        except ValueError:
            continue
    return {**totals, "reported": reported}


def run_llm_stage(role: str, model: str | None, project: Path, prompt: str,
                  timeout: int, logfh) -> dict:
    cmd = ["opencode", "run", "--format", "json", "--archived", "--auto",
           "--title", f"orch-{role}-{project.name}"]
    if model:
        cmd += ["--model", model]
    cmd += ["--agent", role, prompt]
    logfh.write(f"\n===== STAGE {role} model={model or 'default'} =====\n{prompt}\n")
    logfh.flush()
    print(f"  [{role}] model={model or 'opencode default'} (fresh session, {timeout}s cap)")
    started = time.time()
    proc = subprocess.run(cmd, cwd=str(project), capture_output=True, text=True,
                          timeout=timeout)
    elapsed = round(time.time() - started, 1)
    usage = parse_usage(proc.stdout)
    logfh.write(f"--- {role} exit={proc.returncode} {elapsed}s usage={usage}\n")
    logfh.write((proc.stdout or "")[-4000:] + "\n" + (proc.stderr or "")[-2000:] + "\n")
    logfh.flush()
    if proc.returncode != 0:
        raise RuntimeError(f"{role} stage failed (exit {proc.returncode}): "
                           f"{(proc.stderr or proc.stdout)[-800:]}")
    return {"role": role, "model": model or "opencode default", "seconds": elapsed,
            "tokens": usage}


def llm_stage(role, model, project, prompt, timeout, logfh, validator, retries):
    """Run an LLM stage; on validation failure retry once with the error."""
    last_err = None
    for attempt in range(retries + 1):
        p = prompt if attempt == 0 else (
            f"{prompt}\n\nRETRY after validation error: {last_err}\n"
            "Fix exactly that and rewrite the output file.")
        usage = run_llm_stage(role, model, project, p, timeout, logfh)
        try:
            validator(project)
            return usage
        except Exception as exc:  # noqa: BLE001 - validator errors are the retry signal
            last_err = str(exc)
            print(f"  [{role}] validation failed (attempt {attempt + 1}): {last_err}")
    raise RuntimeError(f"{role} stage output invalid after {retries + 1} attempt(s): {last_err}")


# --------------------------------------------------------------------------
# Validation / handoff files
# --------------------------------------------------------------------------

def load_script(project: Path) -> dict:
    f = project / "script.json"
    if not f.is_file():
        raise ValueError("script.json missing (director stage has not run)")
    data = json.loads(f.read_text())
    beats = data.get("beats") or []
    if len(beats) < 3:
        raise ValueError(f"script.json needs >=3 beats, found {len(beats)}")
    for b in beats:
        if not str(b.get("narration", "")).strip():
            raise ValueError(f"beat {b.get('id')} has empty narration")
        if not str(b.get("visual", "")).strip():
            raise ValueError(f"beat {b.get('id')} has empty visual")
        b.setdefault("motion", "slow push-in, subtle parallax")
        b.setdefault("caption_text", None)
        b.setdefault("id", beats.index(b) + 1)
    data.setdefault("voice", "a8de0f76")
    data.setdefault("language", "en")
    data.setdefault("style_seed", "mixed-media paper collage, bold flat accents, single accent color")
    data.setdefault("accent_color", "#C0392B")
    return data


def validate_assets(project: Path, script: dict) -> list:
    f = project / "assets.json"
    if not f.is_file():
        raise ValueError("assets.json missing (collector stage has not run)")
    data = json.loads(f.read_text())
    assets = data.get("assets") or []
    want = [int(b["id"]) for b in script["beats"]]
    got = [int(a.get("beat", -1)) for a in assets]
    if got != want:
        raise ValueError(f"assets.json beat ids {got} != script beats {want}")
    for a in assets:
        if not str(a.get("prompt", "")).strip():
            raise ValueError(f"asset for beat {a.get('beat')} has empty prompt")
    return assets


# --------------------------------------------------------------------------
# Code stages: image fetch + voice (both reuse the mediastudio pipeline,
# which is vendored in this pack) — zero LLM tokens.
# --------------------------------------------------------------------------

def load_pipeline():
    candidates = []
    if os.environ.get("MEDIASTUDIO_PIPELINE_DIR"):
        candidates.append(Path(os.environ["MEDIASTUDIO_PIPELINE_DIR"]).expanduser())
    candidates += [
        PACK_ROOT / "vendored" / "mediastudio" / "pipeline",
        Path.home() / ".agents/skills/mediastudio/pipeline",
        Path.home() / ".config/opencode/skills/mediastudio/pipeline",
        Path.home() / "Downloads/mediastudio",
    ]
    for cand in candidates:
        mod_file = cand / "run_pipeline.py"
        if mod_file.is_file():
            spec = importlib.util.spec_from_file_location("mediastudio_pipeline", mod_file)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod
    raise RuntimeError("mediastudio pipeline not found. Run setup.sh first, "
                       "or set MEDIASTUDIO_PIPELINE_DIR to its folder.")


def fetch_images(pipeline, project: Path, script: dict, assets: list, args) -> dict:
    frames = project / "frames"
    frames.mkdir(parents=True, exist_ok=True)
    provider, key = args.image_provider, None
    if provider in ("auto", "muapi"):
        try:
            key = pipeline.read_muapi_key()
            balance = pipeline.account_balance(key)
        except Exception:  # noqa: BLE001
            if provider == "muapi":
                raise
            provider = "pollinations"
        else:
            if balance is not None and float(balance.get("balance", 0)) > 0:
                provider = "muapi"
            elif provider == "auto":
                provider = "pollinations"
    print(f"  [collector-fetch] provider={provider} model={args.image_model if provider == 'muapi' else 'pollinations/flux'}")
    paths, problems = [], []
    for a in assets:
        out_base = frames / f"beat_{int(a['beat']):02d}"
        try:
            if provider == "muapi":
                got = pipeline.generate_image(key, args.image_model, a["prompt"],
                                              args.image_width, args.image_height,
                                              "16:9", out_base)
            else:
                got = pipeline.generate_pollinations(a["prompt"], args.image_width,
                                                     args.image_height, out_base,
                                                     seed=abs(hash(a["prompt"])) % 1_000_000)
            paths.append(Path(got))
        except Exception as exc:  # noqa: BLE001
            problems.append(f"beat {a['beat']}: {exc}")
            paths.append(make_placeholder(project, int(a["beat"]), script, args))
    return {"provider": provider, "paths": [str(p) for p in paths], "problems": problems}


def make_placeholder(project: Path, beat: int, script: dict, args) -> Path:
    out = project / "frames" / f"beat_{beat:02d}.jpg"
    ffmpeg = shutil.which("ffmpeg") or os.environ.get("FFMPEG", "ffmpeg")
    color = str(script.get("accent_color", "#C0392B")).lstrip("#") or "C0392B"
    subprocess.run([ffmpeg, "-y", "-v", "error", "-f", "lavfi",
                    "-i", f"color=c=0x{color}:s={args.width}x{args.height}",
                    "-frames:v", "1", str(out)], check=True)
    return out


def concat_wavs(wavs: list[Path], out: Path, gap_s: float = 0.5) -> Path:
    """Concatenate same-format PCM wavs with silence gaps (stdlib wave)."""
    if not wavs:
        raise RuntimeError("no wav files to concat")
    params = None
    frames = []
    for w in wavs:
        with wave.open(str(w), "rb") as rf:
            p = rf.getparams()
            if params is None:
                params = p
            elif (p.nchannels, p.sampwidth, p.framerate) != (params.nchannels, params.sampwidth, params.framerate):
                raise RuntimeError(f"wav format mismatch in {w}: {p} vs {params}")
            frames.append(rf.readframes(p.nframes))
        frames.append(b"\x00" * int(params.framerate * gap_s) * params.nchannels * params.sampwidth)
    with wave.open(str(out), "wb") as wf:
        wf.setparams(params)
        for chunk in frames[:-1]:
            wf.writeframes(chunk)
    return out


def voice_stage(pipeline, project: Path, script: dict, args) -> dict:
    info = pipeline.check_voice()
    print(f"  [voice] VoiceStudio ready: engine={info.get('engine')} device={info.get('device')} "
          f"model=OmniVoice voice={args.voice} language={args.language} steps={args.voice_steps}")
    vo_dir = project / "audio" / "vo"
    vo_dir.mkdir(parents=True, exist_ok=True)
    beats_out, wavs = [], []
    for b in script["beats"]:
        wav = vo_dir / f"beat_{int(b['id']):02d}.wav"
        pipeline.tts(b["narration"], wav, args.language, args.voice, args.voice_steps)
        dur = pipeline.audio_duration(wav)
        beats_out.append({"id": int(b["id"]), "file": f"audio/vo/{wav.name}", "duration": round(dur, 3)})
        wavs.append(wav)
        print(f"    beat {b['id']:02d}: {dur:.2f}s")
    total = round(sum(x["duration"] for x in beats_out), 3)
    (project / "vo_durations.json").write_text(
        json.dumps({"beats": beats_out, "total": total}, indent=2))
    concat_wavs(wavs, project / "audio" / "vo_full.wav")
    return {"beats": beats_out, "total": total}


def builder_ffmpeg(pipeline, project: Path, script: dict, durations: dict, args) -> dict:
    images = []
    for b in script["beats"]:
        cand = sorted((project / "frames").glob(f"beat_{int(b['id']):02d}.*"))
        if not cand:
            raise RuntimeError(f"no frame for beat {b['id']}")
        images.append(cand[0])
    out = project / "final" / "film.mp4"
    out.parent.mkdir(parents=True, exist_ok=True)
    summary = pipeline.compose(project / "audio" / "vo_full.wav", images, out,
                               args.width, args.height, args.fps)
    return {"output": str(out), "compose": summary}


# --------------------------------------------------------------------------
# Prompts (scoped: each stage sees only its own inputs)
# --------------------------------------------------------------------------

def director_prompt(topic, length, hint):
    return (
        f"Topic: {topic}\nTarget length: ~{length}s. Style hint: {hint or 'none (derive from topic)'}\n"
        "You are the director. Write brief.md and script.json in this project root "
        "exactly per your agent instructions. Do not read any other files. "
        "Reply with only your JSON summary (<=120 words).")


def collector_prompt():
    return (
        "Read ONLY script.json. Write assets.json exactly per your agent "
        "instructions: one image prompt per beat, shared style_seed/accent_color. "
        "Reply with only your JSON summary (<=80 words).")


def builder_prompt(script, durations, mode):
    offsets, acc = [], 0.0
    for b in durations["beats"]:
        offsets.append({"beat": b["id"], "start": round(acc, 2), "duration": b["duration"]})
        acc += b["duration"]
    return (
        f"Builder mode: {mode}.\n"
        f"Beat offsets (s): {json.dumps(offsets)}\n"
        "Read ONLY script.json, assets.json, vo_durations.json, frames/ and audio/vo_full.wav. "
        "Follow your agent instructions exactly. "
        + ("Build the single-file index.html animation in the project root, synced to audio/vo_full.wav."
           if mode == "animation" else
           "Do not write code; report that ffmpeg mode is orchestrator-handled.")
        + " Reply with only your JSON summary (<=150 words).")


# --------------------------------------------------------------------------

def install_project_agents(project: Path) -> None:
    src = ORCH_DIR / "agents"
    dst = project / ".opencode" / "agents"
    if src.is_dir():
        dst.mkdir(parents=True, exist_ok=True)
        for f in src.glob("*.md"):
            shutil.copy2(f, dst / f.name)

# --------------------------------------------------------------------------
# Stage 5 — EVALUATOR: code pre-checks (0 LLM tokens), then one QC model
# --------------------------------------------------------------------------

def _capture(cmd, timeout=180):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout or "", p.stderr or ""
    except Exception as exc:  # noqa: BLE001
        return -1, "", str(exc)


def qc_prechecks(project: Path, script: dict, durations: dict) -> dict:
    """Deterministic measurements fed to the evaluator model (0 tokens)."""
    metrics: dict = {"durations": durations, "film": None, "frames": [], "audio": {}}
    qc_dir = project / "qc"
    frames_dir = qc_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    beats = durations.get("beats") or []
    offsets, acc = [], 0.0
    for b in beats:
        offsets.append((int(b["id"]), acc + float(b["duration"]) / 2))
        acc += float(b["duration"])
    metrics["narration_total_s"] = round(acc, 3)

    film = project / "final" / "film.mp4"
    ffmpeg = shutil.which("ffmpeg") or os.environ.get("FFMPEG", "ffmpeg")
    if film.is_file():
        rc, out, _ = _capture(["ffprobe", "-v", "error", "-show_entries",
                               "format=duration:stream=codec_type,width,height,avg_frame_rate",
                               "-of", "json", str(film)])
        info = {}
        if rc == 0:
            try:
                info = json.loads(out)
            except ValueError:
                info = {}
        fdur = None
        try:
            fdur = float(info.get("format", {}).get("duration"))
        except (TypeError, ValueError):
            pass
        metrics["film"] = {"duration_s": fdur, "streams": info.get("streams", [])}
        if fdur:
            metrics["sync_drift_s"] = round(fdur - acc, 3)
        for beat_id, t in offsets:
            dest = frames_dir / f"beat_{beat_id:02d}.jpg"
            at = min(t, max(0.0, (fdur or t + 1) - 0.1))
            _capture([ffmpeg, "-y", "-v", "error", "-ss", f"{at:.2f}", "-i", str(film),
                      "-frames:v", "1", "-vf", "scale=640:-2", str(dest)])
    elif (project / "index.html").is_file():
        metrics["film"] = {"animation": "index.html"}
        snap = None
        for cand in (Path.home() / ".agents/skills/bang-motion",
                     Path.home() / ".config/opencode/skills/bang-motion"):
            if (cand / "scripts/snap.mjs").is_file():
                snap = cand
                break
        if snap and (snap / "node_modules/puppeteer").is_dir():
            times = [f"{t:.1f}" for _, t in offsets] or ["1"]
            rc, out, err = _capture(["node", str(snap / "scripts/snap.mjs"),
                                     str(qc_dir / "snap"), *times], timeout=300)
            metrics["snap"] = {"rc": rc, "stderr_tail": err[-400:]}
            snapped = sorted((qc_dir / "snap").glob("*.png"))
            for (beat_id, _t), png in zip(offsets, snapped):
                dest = frames_dir / f"beat_{beat_id:02d}.jpg"
                _capture([ffmpeg, "-y", "-v", "error", "-i", str(png),
                          "-vf", "scale=640:-2", str(dest)])
        else:
            metrics["snap"] = "unavailable (bang-motion puppeteer deps not installed)"
    metrics["frames"] = sorted(str(p.relative_to(project)) for p in frames_dir.glob("*.jpg"))

    # Contact sheet (one image for the evaluator to look at, not N frames).
    sheet = qc_dir / "contact_sheet.jpg"
    jpgs = sorted(frames_dir.glob("*.jpg"))
    if jpgs:
        try:
            from PIL import Image
            thumbs = [Image.open(p).convert("RGB") for p in jpgs]
            w = max(t.width for t in thumbs)
            thumbs = [t.resize((w, int(t.height * w / t.width))) for t in thumbs]
            cols = 3
            rows = (len(thumbs) + cols - 1) // cols
            cell_h = max(t.height for t in thumbs)
            canvas = Image.new("RGB", (cols * w, rows * cell_h), "white")
            for i, t in enumerate(thumbs):
                canvas.paste(t, ((i % cols) * w, (i // cols) * cell_h))
            canvas.save(sheet, quality=80)
            metrics["contact_sheet"] = str(sheet.relative_to(project))
        except Exception as exc:  # noqa: BLE001
            metrics["contact_sheet"] = f"unavailable ({exc}); evaluator reads qc/frames/ directly"

    vo = project / "audio" / "vo_full.wav"
    if vo.is_file():
        audio: dict = {}
        rc, _o, err = _capture([ffmpeg, "-hide_banner", "-i", str(vo), "-vn",
                                "-af", "loudnorm=print_format=json", "-f", "null", "-"])
        m = re.search(r'\{\s*"input_i".*?\}', err, re.S)
        if m:
            try:
                ln = json.loads(m.group(0))
                audio["loudness_I_LUFS"] = ln.get("input_i")
                audio["true_peak_dBTP"] = ln.get("input_tp")
            except ValueError:
                pass
        _rc, _o, err = _capture([ffmpeg, "-hide_banner", "-i", str(vo), "-vn",
                                 "-af", "silencedetect=noise=-50dB:d=0.8", "-f", "null", "-"])
        starts = [float(x) for x in re.findall(r"silence_start:\s*([0-9.]+)", err)]
        ends = [float(x) for x in re.findall(r"silence_end:\s*([0-9.]+)", err)]
        audio["silences_over_0.8s"] = [
            {"start": s, "end": e, "duration": round(e - s, 2)} for s, e in zip(starts, ends)]
        _rc, _o, err = _capture([ffmpeg, "-hide_banner", "-i", str(vo), "-vn",
                                 "-af", "volumedetect", "-f", "null", "-"])
        m = re.search(r"max_volume:\s*(-?[0-9.]+) dB", err)
        if m:
            audio["max_volume_dB"] = float(m.group(1))
        metrics["audio"] = audio

    (qc_dir / "qc_metrics.json").write_text(json.dumps(metrics, indent=2))
    # also at project root for the evaluator prompt's simple file list
    (project / "qc_metrics.json").write_text(json.dumps(metrics, indent=2))
    return metrics


def evaluator_prompt(metrics: dict) -> str:
    small = {k: v for k, v in metrics.items() if k not in ("frames",)}
    return (
        "You are the independent evaluator. Read qc_metrics.json (measurements above), "
        "script.json, vo_durations.json, and look at qc/contact_sheet.jpg if listed in the "
        "metrics, else the frames in qc/frames/. Follow your agent instructions exactly: "
        f"score voice/visual/sync/technical/overall (0-100), verdict pass (overall>=70 and "
        f"no critical/high issues) or fix, route every issue to its owner_stage. "
        f"Metrics snapshot: {json.dumps(small)[:1500]}\n"
        "If the voicestudio transcribe tool is available, transcribe audio/vo_full.wav and "
        "report transcript_check honestly; otherwise report skipped. "
        "Write qc_report.json and reply with only your JSON summary (<=120 words).")


def validate_qc(project: Path) -> dict:
    f = project / "qc_report.json"
    if not f.is_file():
        raise ValueError("qc_report.json missing (evaluator stage has not run)")
    data = json.loads(f.read_text())
    scores = data.get("scores") or {}
    for key in ("voice", "visual", "sync", "technical", "overall"):
        v = scores.get(key)
        if not isinstance(v, (int, float)) or not (0 <= v <= 100):
            raise ValueError(f"qc_report scores.{key} missing/invalid: {v!r}")
    if data.get("verdict") not in ("pass", "fix"):
        raise ValueError(f"qc_report verdict invalid: {data.get('verdict')!r}")
    for issue in data.get("issues") or []:
        if issue.get("owner_stage") not in STAGES[:4]:
            raise ValueError(f"qc_report issue owner_stage invalid: {issue.get('owner_stage')!r}")
    return data


SEVERITY_RANK = {"critical": 0, "high": 1, "medium": 2, "low": 3}


def qc_passed(report: dict, pass_score: int) -> bool:
    overall = float(report["scores"]["overall"])
    blocking = [i for i in report.get("issues") or []
                if i.get("severity") in ("critical", "high")]
    return overall >= pass_score and not blocking


def top_issue_owner(report: dict) -> str:
    issues = sorted(report.get("issues") or [],
                    key=lambda i: SEVERITY_RANK.get(i.get("severity", "low"), 9))
    return issues[0]["owner_stage"] if issues else "builder"


# --------------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser(description="Split-load multi-model video pipeline")
    ap.add_argument("--topic", default="")
    ap.add_argument("--length", type=int, default=60)
    ap.add_argument("--style-hint", default="")
    ap.add_argument("--project-dir", default="")
    ap.add_argument("--projects-root", default=str(Path.home() / "agent-projects"))
    ap.add_argument("--from-stage", choices=STAGES, default="director",
                    help="resume from this stage (skips earlier LLM stages entirely)")
    ap.add_argument("--director-model", default=None)
    ap.add_argument("--collector-model", default=None)
    ap.add_argument("--builder-model", default=None)
    ap.add_argument("--evaluator-model", default=None)
    ap.add_argument("--models-file", default=None)
    ap.add_argument("--voice", default="a8de0f76")
    ap.add_argument("--language", default="en")
    ap.add_argument("--voice-steps", type=int, default=16)
    ap.add_argument("--image-provider", choices=["auto", "muapi", "pollinations"], default="auto")
    ap.add_argument("--image-model", default="flux-schnell")
    ap.add_argument("--image-width", type=int, default=1024)
    ap.add_argument("--image-height", type=int, default=576)
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--height", type=int, default=720)
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--builder-mode", choices=["animation", "ffmpeg"], default="animation")
    ap.add_argument("--skip-qc", action="store_true", help="skip the evaluator stage")
    ap.add_argument("--fix-loops", type=int, default=0,
                    help="if QC fails, auto-rerun only the owning stage (+downstream) this many times")
    ap.add_argument("--qc-pass-score", type=int, default=70)
    ap.add_argument("--stage-timeout", type=int, default=900)
    ap.add_argument("--retries", type=int, default=1)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    models = resolve_models(args)
    if args.from_stage == "evaluator" and args.skip_qc:
        ap.error("--from-stage evaluator contradicts --skip-qc")
    if args.project_dir:
        project = Path(args.project_dir).expanduser()
    elif args.topic:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        project = Path(args.projects_root).expanduser() / f"{stamp}-{slugify(args.topic)}"
    elif args.from_stage != "director":
        ap.error("--project-dir is required when resuming (--from-stage without --topic)")
    else:
        ap.error("--topic is required (or --project-dir with --from-stage)")
    if args.from_stage == "director" and not args.topic and not args.dry_run:
        ap.error("--topic is required for the director stage")

    print_plan(models, args)
    if args.dry_run:
        print(f"[dry-run] project: {project}")
        print(f"[dry-run] stages to run: {STAGES[STAGES.index(args.from_stage):]}")
        print("[dry-run] no sessions started, no files written, no APIs called.")
        return 0

    project.mkdir(parents=True, exist_ok=True)
    install_project_agents(project)
    pipeline = load_pipeline()
    stages: list[dict] = []
    state: dict = {"script": None, "durations": None, "qc": None}

    def do_director(logfh):
        stages.append(llm_stage(
            "director", models["director"], project,
            director_prompt(args.topic, args.length, args.style_hint),
            args.stage_timeout, logfh, lambda p: load_script(p), args.retries))
        state["script"] = load_script(project)
        args.voice = state["script"].get("voice", args.voice)
        args.language = state["script"].get("language", args.language)
        print(f"  [director] {len(state['script']['beats'])} beats, "
              f"style={str(state['script'].get('style_seed', ''))[:60]}")

    def do_collector(logfh):
        script = state["script"]
        stages.append(llm_stage(
            "collector", models["collector"], project, collector_prompt(),
            args.stage_timeout, logfh,
            lambda p: validate_assets(p, script), args.retries))
        assets = validate_assets(project, script)
        t0 = time.time()
        fetched = fetch_images(pipeline, project, script, assets, args)
        stages.append({"role": "collector-fetch (code)", "model": fetched["provider"],
                       "seconds": round(time.time() - t0, 1),
                       "tokens": {"input": 0, "output": 0, "reported": True},
                       "problems": fetched["problems"]})
        (project / "assets_fetched.json").write_text(json.dumps(fetched, indent=2))

    def do_voice():
        t0 = time.time()
        state["durations"] = voice_stage(pipeline, project, state["script"], args)
        stages.append({"role": "voice (code)", "model": "VoiceStudio/OmniVoice",
                       "seconds": round(time.time() - t0, 1),
                       "tokens": {"input": 0, "output": 0, "reported": True}})
        print(f"  [voice] total narration {state['durations']['total']}s "
              f"(target ~{args.length}s)")

    def do_builder(logfh):
        script, durations = state["script"], state["durations"]
        if args.builder_mode == "ffmpeg":
            t0 = time.time()
            built = builder_ffmpeg(pipeline, project, script, durations, args)
            stages.append({"role": "builder (code/ffmpeg)", "model": "ffmpeg compose.py",
                           "seconds": round(time.time() - t0, 1),
                           "tokens": {"input": 0, "output": 0, "reported": True}})
            print(f"  [builder] film: {built['output']}")
            return
        try:
            stages.append(llm_stage(
                "builder", models["builder"], project,
                builder_prompt(script, durations, "animation"),
                args.stage_timeout * 2, logfh,
                lambda p: (_ for _ in ()).throw(ValueError("index.html missing"))
                if not (p / "index.html").is_file() else None,
                args.retries))
            print(f"  [builder] animation: {project / 'index.html'}")
        except Exception as exc:  # noqa: BLE001 - automatic quality fallback
            print(f"  [builder] animation mode failed ({exc}); falling back to ffmpeg builder")
            t0 = time.time()
            built = builder_ffmpeg(pipeline, project, script, durations, args)
            stages.append({"role": "builder (code/ffmpeg fallback)",
                           "model": "ffmpeg compose.py",
                           "seconds": round(time.time() - t0, 1),
                           "tokens": {"input": 0, "output": 0, "reported": True},
                           "note": str(exc)[:300]})
            print(f"  [builder] film: {built['output']}")

    def do_evaluator(logfh):
        print("  [evaluator] code pre-checks (loudness/silence/frames/contact sheet)...")
        metrics = qc_prechecks(project, state["script"] or {"beats": []},
                               state["durations"] or {"beats": [], "total": 0})
        stages.append(llm_stage(
            "evaluator", models["evaluator"], project,
            evaluator_prompt(metrics),
            args.stage_timeout, logfh, lambda p: validate_qc(p), args.retries))
        report = validate_qc(project)
        state["qc"] = report
        s = report["scores"]
        print(f"  [evaluator] overall={s['overall']} voice={s['voice']} visual={s['visual']} "
              f"sync={s['sync']} technical={s['technical']} verdict={report['verdict']}")
        return report

    def run_from(start_idx: int, logfh):
        if start_idx <= 0:
            do_director(logfh)
        elif state["script"] is None:
            try:
                state["script"] = load_script(project)
            except Exception:
                state["script"] = {"beats": []}
        if start_idx <= 1:
            do_collector(logfh)
        elif start_idx < 4:
            validate_assets(project, state["script"])
        if start_idx <= 2 or not (project / "vo_durations.json").is_file():
            if not state["script"].get("beats"):
                raise RuntimeError("voice stage needs script.json beats")
            do_voice()
        elif state["durations"] is None:
            state["durations"] = json.loads((project / "vo_durations.json").read_text())
        if start_idx <= 3:
            do_builder(logfh)
        elif not (project / "final/film.mp4").is_file() and not (project / "index.html").is_file():
            raise RuntimeError("evaluator resume needs a builder output "
                               "(final/film.mp4 or index.html)")

    with (project / "prompts.log").open("a", encoding="utf-8") as logfh:
        start_idx = STAGES.index(args.from_stage)
        for attempt in range(args.fix_loops + 1):
            run_from(start_idx, logfh)
            if args.skip_qc:
                break
            report = do_evaluator(logfh)
            if qc_passed(report, args.qc_pass_score):
                print("  [evaluator] PASS — ship it.")
                break
            owner = top_issue_owner(report)
            print(f"  [evaluator] FAIL (overall={report['scores']['overall']}, "
                  f"pass>={args.qc_pass_score} or critical/high issues). "
                  f"Fix owner: {owner}.")
            if attempt >= args.fix_loops:
                print(f"  Re-run only that stage with:\n"
                      f"    python3 orchestration/orchestrate.py --project-dir {project} "
                      f"--from-stage {owner} --builder-mode {args.builder_mode}")
                break
            print(f"  [fix-loop {attempt + 1}/{args.fix_loops}] re-running "
                  f"from {owner} (earlier stages untouched, their tokens not respent)")
            start_idx = STAGES.index(owner)
            state["qc"] = None

    summary = {"project": str(project), "topic": args.topic, "models": models,
               "stages": stages,
               "llm_tokens": {s["role"]: s["tokens"] for s in stages},
               "qc": state.get("qc"),
               "finished_at": datetime.now().isoformat(timespec="seconds")}
    (project / "usage.json").write_text(json.dumps(summary, indent=2))
    print("\nLoad split (per-model tokens; voice/fetch/prechecks are code = 0 LLM tokens):")
    for s in stages:
        tok = s["tokens"]
        rep = "" if tok.get("reported") else " (provider did not report usage)"
        print(f"  {s['role']:<28} model={str(s['model']):<34} "
              f"in={tok['input']:>7} out={tok['output']:>7}  {s['seconds']}s{rep}")
    if state.get("qc"):
        s = state["qc"]["scores"]
        print(f"\nQC: overall={s['overall']} voice={s['voice']} visual={s['visual']} "
              f"sync={s['sync']} technical={s['technical']} verdict={state['qc']['verdict']}")
    print(f"\nProject: {project}\nSummary: {project / 'usage.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
