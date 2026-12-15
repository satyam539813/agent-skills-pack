#!/usr/bin/env bash
# agent-skills-pack installer (Linux / macOS / WSL / Git Bash)
#
# Installs every skill in manifest.json into the canonical agent-skills
# directory (~/.agents/skills/<id>) and symlinks it into the OpenCode and
# Claude Code skill folders that are selected. GitHub-sourced skills are
# cloned from their upstream repo at install time; vendored skills are
# copied from ./vendored/. Optionally installs RTK (Rust Token Killer)
# and plugs it into OpenCode + Claude Code, and optionally installs the
# two skills that need real dependencies (claude-drawing, bang-motion).
#
# Usage:
#   ./setup.sh [--dry-run] [--force] [--skip-rtk] [--deps]
#              [--only id1,id2] [--agents canonical,opencode,claude]
#
# Nothing here needs sudo. Re-running is safe: existing skills are kept
# unless --force is given (then the old copy is moved to <id>.bak.<time>).
set -euo pipefail

PACK_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"
CANONICAL="${SKILLS_CANONICAL:-$HOME/.agents/skills}"
OPENCODE_DIR="$HOME/.config/opencode/skills"
CLAUDE_DIR="$HOME/.claude/skills"

DRY_RUN=0; FORCE=0; WITH_RTK=1; WITH_DEPS=0; ONLY=""; AGENTS="canonical,opencode,claude"
while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) DRY_RUN=1 ;;
    --force) FORCE=1 ;;
    --skip-rtk) WITH_RTK=0 ;;
    --deps) WITH_DEPS=1 ;;
    --only) ONLY="${2:?--only needs a comma list}"; shift ;;
    --agents) AGENTS="${2:?--agents needs a comma list}"; shift ;;
    -h|--help) sed -n '2,25p' "$0"; exit 0 ;;
    *) echo "unknown option: $1 (see --help)" >&2; exit 2 ;;
  esac
  shift
done

case ",$AGENTS," in *",opencode,"*) LINK_OPENCODE=1 ;; *) LINK_OPENCODE=0 ;; esac
case ",$AGENTS," in *",claude,"*)   LINK_CLAUDE=1   ;; *) LINK_CLAUDE=0   ;; esac

run() { if [ "$DRY_RUN" = 1 ]; then echo "  [dry-run] $*"; else echo "  $ $*"; eval "$*"; fi; }
warn() { echo "  WARN: $*" >&2; }

command -v git >/dev/null 2>&1 || { echo "error: git is required" >&2; exit 1; }
command -v python3 >/dev/null 2>&1 || { echo "error: python3 is required (to read manifest.json)" >&2; exit 1; }
[ -f "$PACK_DIR/manifest.json" ] || { echo "error: manifest.json not found next to setup.sh" >&2; exit 1; }

MANIFEST_TSV="$(mktemp)"
trap 'rm -f "$MANIFEST_TSV"' EXIT
python3 - "$PACK_DIR/manifest.json" > "$MANIFEST_TSV" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
for s in d["skills"]:
    print("\t".join([s["id"], s["source_type"], s.get("repo", ""), s.get("subpath", "."), s.get("ref", "")]))
PY

WORK="$(mktemp -d)"; trap 'rm -rf "$WORK" "$MANIFEST_TSV"' EXIT
declare -A CLONED=()
installed=0; skipped=0; failed=0

copy_tree() { # src dest extra-tar-excludes...
  local src="$1" dest="$2"; shift 2
  mkdir -p "$dest"
  (cd "$src" && tar --exclude=.git --exclude=node_modules --exclude=__pycache__ \
      --exclude='*.pyc' --exclude=.DS_Store "$@" -cf - .) | (cd "$dest" && tar -xf -)
}

link_skill() { # id
  local id="$1" root
  for pair in "$LINK_OPENCODE:$OPENCODE_DIR" "$LINK_CLAUDE:$CLAUDE_DIR"; do
    [ "${pair%%:*}" = 1 ] || continue
    root="${pair#*:}"
    mkdir -p "$root" 2>/dev/null || true
    if [ -e "$root/$id" ] || [ -L "$root/$id" ]; then
      echo "  link exists: $root/$id"
    elif [ "$DRY_RUN" = 1 ]; then
      echo "  [dry-run] ln -s $CANONICAL/$id $root/$id"
    else
      ln -s "$CANONICAL/$id" "$root/$id" && echo "  linked: $root/$id"
    fi
  done
}

while IFS=$'\t' read -r id stype repo subpath ref; do
  [ -n "$id" ] || continue
  if [ "$stype" = "builtin-excluded" ]; then echo "== $id: skipped ($stype)"; continue; fi
  if [ -n "$ONLY" ]; then case ",$ONLY," in *",$id,"*) ;; *) continue ;; esac; fi
  echo "== $id ($stype)"
  dest="$CANONICAL/$id"

  if [ -e "$dest" ] && [ "$FORCE" != 1 ]; then
    echo "  already installed, keeping. Use --force to reinstall."; skipped=$((skipped+1)); link_skill "$id"; continue
  fi
  if [ "$DRY_RUN" = 1 ]; then
    if [ "$stype" = github ]; then echo "  [dry-run] clone $repo (subpath: $subpath${ref:+, ref: $ref}) -> $dest"
    else echo "  [dry-run] copy vendored/$id -> $dest"; fi
    link_skill "$id"; continue
  fi
  if [ -e "$dest" ]; then mv "$dest" "$dest.bak.$(date +%s)"; echo "  backed up previous copy"; fi

  case "$stype" in
    github)
      key="$repo"
      if [ -z "${CLONED[$key]:-}" ]; then
        clone_dir="$WORK/clone$((${#CLONED[@]}+1))"
        echo "  cloning $repo"
        git clone --depth 1 -q "$repo" "$clone_dir" || { warn "clone failed: $repo"; failed=$((failed+1)); continue; }
        if [ -n "$ref" ] && [ "$ref" != "null" ]; then
          (cd "$clone_dir" && git fetch -q --depth 1 origin "$ref" && git checkout -q FETCH_HEAD) \
            || warn "could not check out pinned ref $ref for $id, using latest"
        fi
        CLONED[$key]="$clone_dir"
      fi
      src="${CLONED[$key]}"
      [ "$subpath" = "." ] || src="$src/$subpath"
      if [ ! -d "$src" ]; then warn "subpath not found in repo: $subpath"; failed=$((failed+1)); continue; fi
      # claude-drawing's examples/ is ~150MB of sample images the skill
      # itself does not need at runtime (see manifest notes).
      extra=""
      case "$repo" in *claude-drawing-skill*) extra="--exclude=examples/*.jpg --exclude=examples/*.gif" ;; esac
      # shellcheck disable=SC2086
      copy_tree "$src" "$dest" $extra
      ;;
    vendored)
      src="$PACK_DIR/vendored/$id"
      [ -d "$src" ] || { warn "vendored copy missing: $src"; failed=$((failed+1)); continue; }
      copy_tree "$src" "$dest"
      ;;
    *) warn "unknown source_type $stype"; failed=$((failed+1)); continue ;;
  esac

  if [ -f "$dest/SKILL.md" ]; then installed=$((installed+1)); echo "  installed -> $dest"; link_skill "$id"
  else warn "no SKILL.md after install (looked in $dest)"; failed=$((failed+1)); fi
done < "$MANIFEST_TSV"

# fingerprint/swipe-graph upstream also ships two tiny wrapper commands.
for cmd in fingerprint swipe; do
  if [ -f "$CANONICAL/fingerprint/tools/$cmd.mjs" ] && [ "$DRY_RUN" != 1 ]; then
    mkdir -p "$HOME/.local/bin"
    if [ ! -e "$HOME/.local/bin/$cmd" ]; then
      printf '#!/bin/sh\nexec node "%s/fingerprint/tools/%s.mjs" "$@"\n' "$CANONICAL" "$cmd" > "$HOME/.local/bin/$cmd"
      chmod +x "$HOME/.local/bin/$cmd"; echo "wrapper: ~/.local/bin/$cmd"
    fi
  fi
done

if [ "$WITH_DEPS" = 1 ] && [ "$DRY_RUN" != 1 ]; then
  echo "== optional dependencies"
  if [ -d "$CANONICAL/claude-drawing" ] && ! python3 -c 'import numpy, PIL' 2>/dev/null; then
    python3 -m pip install --user -r "$CANONICAL/claude-drawing/requirements.txt" \
      || warn "claude-drawing deps: install numpy + Pillow manually (pip install --user numpy Pillow)"
  fi
  if [ -d "$CANONICAL/bang-motion" ] && command -v npm >/dev/null 2>&1; then
    (cd "$CANONICAL/bang-motion" && npm init -y >/dev/null 2>&1; npm install puppeteer \
      && (npm install-scripts approve puppeteer >/dev/null 2>&1 || true) \
      && printf 'node_modules/\npackage.json\npackage-lock.json\n' >> .git/info/exclude 2>/dev/null || true) \
      || warn "bang-motion puppeteer install failed (optional: only snap/export scripts need it)"
  fi
fi

if [ "$WITH_RTK" = 1 ]; then
  echo "== RTK (Rust Token Killer)"
  export PATH="$HOME/.local/bin:$PATH"
  if ! command -v rtk >/dev/null 2>&1; then
    if [ "$DRY_RUN" = 1 ]; then echo "  [dry-run] install RTK via official install.sh"
    else curl -fsSL https://raw.githubusercontent.com/rtk-ai/rtk/refs/heads/master/install.sh | sh \
         || warn "RTK install failed (non-fatal; install manually: https://github.com/rtk-ai/rtk)"
    fi
  fi
  if command -v rtk >/dev/null 2>&1 && [ "$DRY_RUN" != 1 ]; then
    rtk gain >/dev/null 2>&1 || warn "rtk found but 'rtk gain' fails — you may have the wrong 'rtk' (Rust Type Kit). See README."
    rtk init -g --opencode --auto-patch || warn "rtk init failed (non-fatal; run it manually later)"
  elif [ "$DRY_RUN" = 1 ]; then echo "  [dry-run] rtk init -g --opencode --auto-patch"
  fi
fi

echo ""
echo "Done. installed=$installed skipped=$skipped failed=$failed"
echo "Next: restart OpenCode / Claude Code so new skills + plugins load."
echo "      vox-explainer needs ATLASCLOUD_API_KEY in your environment (see README)."
