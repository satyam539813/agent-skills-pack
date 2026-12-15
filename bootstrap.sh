#!/usr/bin/env bash
# agent-skills-pack — ONE-COMMAND full setup (skills + RTK + VoiceStudio)
#
#   git clone https://github.com/satyam539813/agent-skills-pack.git && cd agent-skills-pack && ./bootstrap.sh
#
# …or fetched remotely — no arguments, no editing, copy-paste and go:
#   curl -fsSL https://raw.githubusercontent.com/satyam539813/agent-skills-pack/main/bootstrap.sh | bash
#
# What it does, in order:
#   1. Prints the full plan: every skill, tool and AI model it will
#      install or configure (local downloads vs remote APIs).
#   2. Runs ./setup.sh with --deps --install-voicestudio:
#        - 39 skills (32 cloned from upstream GitHub repos, 7 vendored)
#          into ~/.agents/skills, symlinked into OpenCode + Claude Code
#        - RTK binary + OpenCode plugin + Claude Code hook
#        - VoiceStudio AppImage (if missing) + voicestudio MCP registration
#        - optional deps: claude-drawing (numpy/Pillow), bang-motion
#          puppeteer (downloads Chrome for Testing)
#   3. Optionally launches VoiceStudio so you can accept the OmniVoice
#      model licence (the model itself downloads inside the app).
#
# Flags are forwarded to setup.sh. Extras understood here:
#   --no-deps     don't add --deps      --skip-voice   don't add --install-voicestudio
# Env: AGENT_SKILLS_PACK_REPO=<url>  (used in curl mode)
set -euo pipefail

print_plan() {
  cat <<'EOF'
======================================================================
 agent-skills-pack — full setup plan (OpenCode assumed already installed)
======================================================================
 AI MODELS — local (downloaded by the app/tool named, not by this script)
   * OmniVoice (k2-fsa/OmniVoice) ....... VoiceStudio TTS model. The app
     downloads it on FIRST LAUNCH after you accept its licence in the
     Model Catalogue. Voice: profile a8de0f76 "Female - Warm" is the
     mediastudio default (pick/create others in VoiceStudio).
 AI MODELS — remote (nothing to download; API key + credits at runtime)
   * xAI TTS v1 ........................ vox-explainer narration
   * Seedream 5.0 Pro .................. vox-explainer keyframes 🔑 ATLASCLOUD_API_KEY
   * Gemini Omni Flash ................. vox-explainer animation
   * MiniMax Music 2.6 ................. vox-explainer music
   * Evaluator/QC (vision model) ....... scores finished video + voice
     in orchestration/orchestrate.py; your configured model, no download
   * MuAPI flux-schnell (default) ...... mediastudio images 🔑 MUAPI_API_KEY
     (alt: flux-dev, seedream-5.0-flash, nano-banana, qwen-image;
      free fallback: Pollinations, no key, ~45s/image + watermark)
   * No other ML models: claude-drawing paints procedurally with
     numpy/Pillow; the remaining skills are instructions + scripts.
 TOOLS / DOWNLOADS
   * 39 skills: 32 cloned from upstream GitHub repos + 7 vendored here
   * 5 role agents (director/collector/voice-producer/builder/evaluator)
     -> ~/.config/opencode/agents for split-load orchestration
   * RTK (Rust Token Killer) binary .... latest release via upstream
     install.sh -> ~/.local/bin/rtk + OpenCode plugin + Claude hook
   * VoiceStudio AppImage .............. ~190 MB, latest release from
     github.com/debpalash/VoiceStudio -> ~/.local/bin/VoiceStudio
     (skipped if already installed; --skip-voice to skip entirely)
   * Chrome for Testing ................ bang-motion only, via puppeteer
     npm postinstall (--deps); can be hundreds of MB in ~/.cache/puppeteer
   * Large clones to expect: directing-stickman-videos upstream
     (~700 MB incl. assets) and claude-drawing (~180 MB incl. gallery
     examples that the installer then excludes from your skills folder)
======================================================================
EOF
}

# ---- locate / fetch the pack ----------------------------------------------
SCRIPT_DIR=""
if [ -f "${BASH_SOURCE[0]:-}" ] && [ -f "$(dirname "${BASH_SOURCE[0]}")/manifest.json" ]; then
  SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
fi

if [ -z "$SCRIPT_DIR" ]; then
  # Default: this repo. Override with AGENT_SKILLS_PACK_REPO=<url> or a
  # first positional argument (e.g. a fork) if you ever need to.
  REPO_URL="${AGENT_SKILLS_PACK_REPO:-}"
  case "${1:-}" in
    -*) ;;                                        # first arg is a flag: use default repo
    "") ;;                                        # no args: use default repo
    *) [ -n "$REPO_URL" ] || REPO_URL="$1"; shift ;;  # first arg is a repo URL: consume it
  esac
  [ -n "$REPO_URL" ] || REPO_URL="https://github.com/satyam539813/agent-skills-pack.git"
  command -v git >/dev/null 2>&1 || { echo "error: git is required for curl mode" >&2; exit 1; }
  CLONE_DIR="$(mktemp -d)/agent-skills-pack"
  echo "Cloning $REPO_URL"
  git clone --depth 1 -q "$REPO_URL" "$CLONE_DIR"
  SCRIPT_DIR="$CLONE_DIR"
fi

# ---- translate bootstrap-only flags, forward the rest ----------------------
SETUP_ARGS=()
WANT_DEPS=1; WANT_VS=1; DRY_RUN=0
for a in "$@"; do
  case "$a" in
    --no-deps) WANT_DEPS=0 ;;
    --skip-voice) WANT_VS=0; SETUP_ARGS+=("$a") ;;
    --dry-run) DRY_RUN=1; SETUP_ARGS+=("$a") ;;
    *) SETUP_ARGS+=("$a") ;;
  esac
done
[ "$WANT_DEPS" = 1 ] && SETUP_ARGS+=(--deps)
[ "$WANT_VS" = 1 ] && SETUP_ARGS+=(--install-voicestudio)

print_plan
echo ""
echo "Running setup: ./setup.sh ${SETUP_ARGS[*]:-}"
cd "$SCRIPT_DIR"
./setup.sh "${SETUP_ARGS[@]}"

# ---- offer to launch VoiceStudio so the OmniVoice licence can be accepted --
if [ "$WANT_VS" = 1 ] && [ "$DRY_RUN" != 1 ] && [ -t 0 ] && [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; then
  VS_BIN="$(command -v VoiceStudio || true)"
  [ -n "$VS_BIN" ] || { [ -x "$HOME/.local/bin/VoiceStudio" ] && VS_BIN="$HOME/.local/bin/VoiceStudio"; }
  if [ -n "$VS_BIN" ]; then
    read -r -p "Launch VoiceStudio now so you can accept the OmniVoice licence + download the model? [Y/n] " reply </dev/tty || reply="n"
    case "$reply" in
      n|N|no|NO) echo "Skipped. Launch it later with: VoiceStudio" ;;
      *)
        nohup "$VS_BIN" >/dev/null 2>&1 &
        echo "VoiceStudio launched (pid $!). In the app: Model Catalogue -> accept k2-fsa/OmniVoice licence -> download."
        ;;
    esac
  fi
fi

cat <<'EOF'

======================================================================
 DONE — final checklist
   1. Restart OpenCode (skills + rtk plugin + voicestudio MCP load).
   2. VoiceStudio: launch it, accept the k2-fsa/OmniVoice licence in
      Model Catalogue (that download is the local TTS model setup).
   3. Env keys (never commit these): ATLASCLOUD_API_KEY (vox-explainer),
      MUAPI_API_KEY (mediastudio paid images; Pollinations free fallback).
   4. Smoke tests:  opencode plugin list | grep rtk
                    rtk gain
                    ask OpenCode: "make a 30s opener for a notes app"
======================================================================
EOF
