#!/usr/bin/env python3
"""Compose a narrated slideshow video from images + a voiceover.

Creates one Ken Burns (zoom) segment per image, fades between them, and muxes
the narration audio into a final H.264/AAC MP4.

Usage:
    python3 compose.py --audio narration.wav --images a.png b.png c.png \
        --output final.mp4
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

FFMPEG = "ffmpeg"
VIDEO_CODEC_ARGS = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "19"]

# VoiceStudio ships an ffmpeg build with libx264; Fedora's system ffmpeg often
# only has OpenH264. Prefer whatever this machine actually provides.
BUNDLED_FFMPEG = (
    Path.home()
    / ".config/VoiceStudio/runtime/project/.venv/lib/python3.11/"
    "site-packages/imageio_ffmpeg/binaries/ffmpeg-linux-x86_64-v7.0.2"
)


class ComposeError(RuntimeError):
    pass


def pick_encoder(preset, crf):
    """Return (ffmpeg_path, codec_args) for the best available H.264 encoder."""
    candidates = [os.environ.get("FFMPEG"), shutil.which("ffmpeg"), str(BUNDLED_FFMPEG)]
    openh264 = None
    for candidate in candidates:
        if not candidate or not Path(candidate).is_file():
            continue
        try:
            proc = subprocess.run(
                [candidate, "-hide_banner", "-encoders"],
                capture_output=True, text=True, timeout=20,
            )
        except (OSError, subprocess.TimeoutExpired):
            continue
        encoders = proc.stdout or ""
        if "libx264" in encoders:
            return candidate, [
                "-c:v", "libx264", "-preset", preset, "-crf", str(crf),
            ]
        if openh264 is None and "libopenh264" in encoders:
            openh264 = (candidate, ["-c:v", "libopenh264", "-b:v", "4M"])
    if openh264:
        return openh264
    raise ComposeError(
        "no H.264 encoder found (need libx264 or libopenh264); "
        "install ffmpeg with x264 support or set FFMPEG=/path/to/ffmpeg"
    )


def run(cmd, timeout=None):
    proc = subprocess.run(
        [str(c) for c in cmd],
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "").strip()[-3000:]
        raise ComposeError(f"command failed ({proc.returncode}): {' '.join(map(str, cmd))}\n{tail}")
    return proc


def probe_audio_duration(path):
    proc = run([
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "csv=p=0", path,
    ])
    try:
        return float(proc.stdout.strip())
    except ValueError as exc:
        raise ComposeError(f"could not read audio duration from {path}") from exc


def probe_media(path):
    proc = run([
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration,size:stream=codec_type,codec_name,width,height",
        "-of", "json", path,
    ])
    return json.loads(proc.stdout)


def build_segment(image, index, frames, duration, width, height, fps, fade, out_path):
    # Oversample 2x so the pan/zoom stays sharp.
    sw, sh = width * 2, height * 2
    if index % 2 == 0:
        zoom = f"1+0.10*on/{frames}"
    else:
        zoom = f"max(1.0,1.10-0.10*on/{frames})"

    fade_d = min(fade, max(0.05, duration / 4))
    fade_out_start = max(0.0, duration - fade_d)

    vf = (
        f"scale={sw}:{sh}:force_original_aspect_ratio=increase,"
        f"crop={sw}:{sh},"
        f"zoompan=z='{zoom}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
        f"d={frames}:s={width}x{height}:fps={fps},"
        f"fade=t=in:st=0:d={fade_d:.3f},"
        f"fade=t=out:st={fade_out_start:.3f}:d={fade_d:.3f},"
        "format=yuv420p"
    )

    run([
        FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
        "-i", image,
        "-vf", vf,
        "-frames:v", str(frames),
        "-an",
        *VIDEO_CODEC_ARGS,
        "-r", str(fps),
        out_path,
    ], timeout=1800)


def main():
    ap = argparse.ArgumentParser(description="Compose a narrated slideshow video")
    ap.add_argument("--audio", required=True, help="narration audio file")
    ap.add_argument("--images", nargs="+", required=True, help="images in display order")
    ap.add_argument("--output", required=True, help="output .mp4 path")
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--height", type=int, default=720)
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--tail", type=float, default=1.0, help="seconds of quiet video after narration")
    ap.add_argument("--fade", type=float, default=0.4, help="fade duration per segment")
    ap.add_argument("--crf", type=int, default=19)
    ap.add_argument("--preset", default="veryfast")
    ap.add_argument("--keep-temp", action="store_true")
    args = ap.parse_args()

    audio = Path(args.audio).expanduser().resolve()
    images = [Path(p).expanduser().resolve() for p in args.images]
    output = Path(args.output).expanduser().resolve()

    global FFMPEG, VIDEO_CODEC_ARGS
    FFMPEG, VIDEO_CODEC_ARGS = pick_encoder(args.preset, args.crf)

    if not audio.is_file():
        raise ComposeError(f"audio not found: {audio}")
    missing = [str(p) for p in images if not p.is_file()]
    if missing:
        raise ComposeError("missing images: " + ", ".join(missing))
    if not images:
        raise ComposeError("at least one image is required")

    output.parent.mkdir(parents=True, exist_ok=True)
    audio_duration = probe_audio_duration(audio)
    total = audio_duration + max(0.0, args.tail)
    per_image = total / len(images)
    frames = max(2, round(per_image * args.fps))

    tmp = Path(tempfile.mkdtemp(prefix=".compose-", dir=output.parent))
    print(json.dumps({
        "stage": "compose",
        "audio_duration_s": round(audio_duration, 3),
        "total_duration_s": round(total, 3),
        "images": len(images),
        "per_image_s": round(per_image, 3),
    }), file=sys.stderr, flush=True)

    try:
        segments = []
        for i, image in enumerate(images):
            seg = tmp / f"seg-{i:02d}.mp4"
            build_segment(
                str(image), i, frames, per_image,
                args.width, args.height, args.fps, args.fade,
                str(seg),
            )
            segments.append(seg)
            print(json.dumps({"stage": "segment", "index": i + 1, "of": len(images)}),
                  file=sys.stderr, flush=True)

        concat_list = tmp / "segments.txt"
        with concat_list.open("w", encoding="utf-8") as fh:
            for seg in segments:
                escaped = str(seg).replace("'", "'\\''")
                fh.write(f"file '{escaped}'\n")

        silent = tmp / "silent.mp4"
        run([
            FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "concat", "-safe", "0", "-i", str(concat_list),
            "-c", "copy", "-an", str(silent),
        ], timeout=600)

        run([
            FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
            "-i", str(silent),
            "-i", str(audio),
            "-filter_complex", f"[1:a]apad=whole_dur={total:.3f}[a]",
            "-map", "0:v", "-map", "[a]",
            "-c:v", "copy",
            "-c:a", "aac", "-b:a", "192k",
            "-t", f"{total:.3f}",
            "-movflags", "+faststart",
            str(output),
        ], timeout=600)

        info = probe_media(str(output))
        streams = info.get("streams", [])
        video = next((s for s in streams if s.get("codec_type") == "video"), {})
        fmt = info.get("format", {})
        summary = {
            "ok": True,
            "output": str(output),
            "duration_s": round(float(fmt.get("duration", total)), 2),
            "size_mb": round(float(fmt.get("size", 0)) / (1024 * 1024), 2),
            "width": video.get("width"),
            "height": video.get("height"),
            "video_codec": video.get("codec_name"),
            "segments": len(images),
        }
        print(json.dumps(summary, indent=2))
        return 0
    finally:
        if args.keep_temp:
            print(f"kept temp dir: {tmp}", file=sys.stderr)
        else:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ComposeError, subprocess.TimeoutExpired) as exc:
        print(f"compose error: {exc}", file=sys.stderr)
        sys.exit(1)
