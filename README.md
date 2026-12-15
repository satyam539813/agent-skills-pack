# agent-skills-pack

**One-command reinstall of a complete AI coding-agent skill setup** — 40 skills for
OpenCode, Claude Code and any other Agent-Skills-compatible agent, plus the
[RTK](https://github.com/rtk-ai/rtk) token-savings plugin/hook, exactly as set up on
the author's Fedora workstation (OpenCode v2.5.1).

Clone this repo on a new machine, run the setup script, restart your agent. Done.

> **How to read this:** [Quick start](#quick-start) gets you running ·
> [What's in the pack](#whats-in-the-pack) lists every skill ·
> [Per-skill setup notes](#per-skill-setup-notes) covers the skills that need
> extra tools, keys or money · [Updating & uninstalling](#updating--uninstalling),
> [Adding new skills](#adding-new-skills-to-the-pack) and
> [Troubleshooting](#troubleshooting) for everything else.

---

## Quick start

### ⭐ One command — the entire setup (skills + RTK + VoiceStudio)

With OpenCode already installed, this single terminal command does
everything: prints the full plan (**which models it installs/configures** —
local OmniVoice via VoiceStudio vs. remote Atlas/MuAPI models), installs
all 39 skills, RTK, the VoiceStudio AppImage, and optional deps, registers
the `voicestudio` + `rtk` OpenCode integrations, then offers to launch
VoiceStudio so you can accept the OmniVoice licence:

```bash
git clone https://github.com/satyam539813/agent-skills-pack.git && cd agent-skills-pack && ./bootstrap.sh
```

(No editing needed — copy, paste, done. From the tarball: extract it and
run `./bootstrap.sh` the same way. Remote form, no clone first:
`curl -fsSL https://raw.githubusercontent.com/satyam539813/agent-skills-pack/main/bootstrap.sh | bash`
— the script clones this repo itself, no arguments required.)

`bootstrap.sh` flags: `--no-deps` (skip --deps), `--skip-voice` (skip
VoiceStudio), everything else forwards to `setup.sh` (`--dry-run`,
`--only`, `--agents`, …). **Models, honestly:** the only ML model
downloaded locally is the app's OmniVoice inside VoiceStudio (triggered
by your licence acceptance on first launch); Atlas Cloud (Seedream /
Gemini Omni / xAI TTS / MiniMax) and MuAPI (flux) models are remote APIs
— configured, not installed.

### Linux / macOS / WSL / Git Bash (manual, step by step)

```bash
git clone https://github.com/satyam539813/agent-skills-pack.git
cd agent-skills-pack

./setup.sh                # install all skills + RTK
./setup.sh --deps         # also install the optional heavy deps (see below)
./setup.sh --dry-run      # preview only, writes nothing
./setup.sh --only bang-motion,vox-explainer,claude-drawing   # a subset
```

Then **restart OpenCode / Claude Code** (skills and plugins load at startup)
and ask for e.g. *"make a 30-second opener for my app"*.

### Windows (PowerShell)

```powershell
git clone https://github.com/satyam539813/agent-skills-pack.git
cd agent-skills-pack
powershell -ExecutionPolicy Bypass -File .\install.ps1            # all skills + RTK via winget
powershell -ExecutionPolicy Bypass -File .\install.ps1 -SkipRtk   # without RTK
```

Requirements for the installer itself: `git` and `python3` (Linux/macOS) —
nothing else. Everything per-skill is listed in
[Per-skill setup notes](#per-skill-setup-notes).

### `setup.sh` options

| Flag | Effect |
|---|---|
| `--dry-run` | Print what would happen, write nothing. |
| `--only a,b,c` | Install only the listed skill ids. |
| `--force` | Reinstall even if present (old copy → `<id>.bak.<timestamp>`). |
| `--skip-rtk` | Don't install/configure RTK. |
| `--deps` | Also install optional dependencies: `numpy`+`Pillow` for `claude-drawing`, `puppeteer` for `bang-motion`'s snapshot/MP4-export scripts. |
| `--agents canonical,opencode,claude` | Which agent folders to link into (default: all three). |
| `--install-voicestudio` | Download the latest VoiceStudio AppImage (Linux x86_64, ~190 MB) to `~/.local/bin/VoiceStudio` if missing — the local TTS/voice-cloning engine behind `mediastudio`. Also registers its MCP server in OpenCode. |
| `--skip-voice` | Skip the VoiceStudio check/MCP registration entirely. |
| `SKILLS_CANONICAL=/path` (env) | Override the canonical skills directory (default `~/.agents/skills`). |

Re-running the installer is safe and idempotent: existing skills are kept
unless `--force` is passed.

---

## What's in the pack

40 catalogued skills — see **[CATALOG.md](CATALOG.md)** for the full table
(description, source, install type for each). In short:

| Group | Count | How it's installed |
|---|---:|---|
| From GitHub | 32 | Cloned from the upstream repo in `manifest.json` at install time (pinned to the author's commit where a lockfile recorded one) |
| Vendored in this repo | 7 | Copied from `vendored/<id>/` (repackaged bundles + personal skills, below) |
| Built-in, excluded | 1 | `loop` — Grok's own synced skill, not portable; listed for completeness |

**Groups by purpose** (ids are in the catalog): motion/video generation
(`bang-motion`, `hyperframes*`, `remotion-video`, `showtime`, `bb-video`),
explainers (`vox-explainer`, `explainer-video`, `cinematic-film`,
`directing-stickman-videos`, `video-decompiler`, `chart-animation`,
`animated-infographic`, `javascript-animation`, `talking-head-b-roll`,
`reverse-any-video`), design/image (`claude-drawing`, `huashu-design`,
`huashu-art-motion`, `cinema-dna-21x9x3`, `figma-designer`,
`landing-page-design`), motion craft (`animation-principles`,
`motion-art-direction`, `motion-design`), production plumbing
(`media-use`, `style-sampling`, `repo-launch-video`, `lower-thirds`,
`ultimate-video-editor`, `mediastudio`), engines (`raea`, `bevy`,
`blender`, `threejs`) and research (`fingerprint`, `swipe-graph`), plus
`grok-cli` for driving the local Grok CLI.

### How installation lays out files

Mirroring the author's machine — **one real copy, symlinked elsewhere**,
so an update in one place updates every agent:

```
~/.agents/skills/<id>/            <- canonical real copy (all 39 installable skills)
~/.config/opencode/skills/<id>    -> symlink to canonical   (OpenCode)
~/.claude/skills/<id>             -> symlink to canonical   (Claude Code)
```

`~/.agents/skills` is the generic [Agent Skills](https://agentskills.io)
directory: many tools discover skills from there directly. If a folder
already contains a real (non-symlink) copy, the installer leaves it alone
and tells you. On Windows the PowerShell installer copies instead of
linking (`-Link` tries junctions first).

Excluded from every install: `.git/`, `node_modules/`, `__pycache__/`.
`claude-drawing` additionally skips `examples/*.jpg|gif` (~150 MB of sample
pictures the skill doesn't need at runtime — clone the upstream repo if you
want the gallery).

---

## RTK — token savings (installed by default, `--skip-rtk` to opt out)

[RTK (Rust Token Killer)](https://github.com/rtk-ai/rtk) is a small Rust
binary that compresses shell-command output (test runs, `git status`,
build logs…) before your agent reads it — failures only, compact summaries —
which noticeably slows context growth in long sessions. The setup:

1. installs the official prebuilt binary (`~/.local/bin/rtk` via upstream's
   checksum-verified `install.sh`; `winget install rtk-ai.rtk` on Windows),
2. runs `rtk init -g --opencode --auto-patch`, which installs the OpenCode
   plugin (`~/.config/opencode/plugins/rtk.ts`, auto-discovered) and the
   Claude Code `PreToolUse` hook (`rtk hook claude` in
   `~/.claude/settings.json`, with a `.bak` backup).

Verify: `opencode plugin list` should show `rtk … local`, and `rtk gain`
shows the savings dashboard. **Restart the agent** for the hook/plugin to
activate. Honest expectations: RTK cuts *bash output* (the author measured
50–97% on verbose commands, 0% on already-terse ones). It does not reduce
prompts, file-read tool output, or model output tokens, so whole-bill
savings are far smaller than the per-command percentages. `rtk bypass <cmd>`
runs any command unfiltered. Beware the name collision: the crates.io `rtk`
(Rust Type Kit) is a different project — if `rtk gain` says "not a rtk
command", you installed the wrong one.

---

## Multi-model orchestration — split the load, save tokens per model

Instead of one model doing everything (deciding, collecting, voicing,
building — all in one ever-growing context), `orchestration/orchestrate.py`
runs **one specialised model per stage**, each in a fresh isolated
session, handing off **files, not chat history**:

| Stage | Role | Model choice | Output |
|---|---|---|---|
| 1 | Director | your **strongest** model | `brief.md` + `script.json` |
| 2 | Collector | your **cheapest/fast** model (+ code fetches the images) | `assets.json` → `frames/` |
| 3 | Voice | **no LLM** — code calls local VoiceStudio (OmniVoice) | `audio/vo/*.wav` + durations |
| 4 | Builder | strong coding model, or pure-code ffmpeg | `index.html` or `final/film.mp4` |
| 5 | Evaluator | **vision** model (different family than builder ideally) | `qc_report.json` scores + verdict |

The evaluator first gets free code measurements (loudness, silences,
sync drift, a contact sheet) and judges from those plus one sheet
image; failures route back to the **owning stage only** (`--fix-loops`),
so a voice flaw never respents script/collector tokens. Per-role token
use is printed at the end and saved to the project's `usage.json`.

```bash
cp orchestration/models.example.json orchestration/models.json   # set your 4 model ids (`opencode models`)
python3 orchestration/orchestrate.py --topic "How container ports work" --length 60
python3 orchestration/orchestrate.py --topic "..." --builder-mode ffmpeg   # zero builder-LLM cost
python3 orchestration/orchestrate.py --project-dir ~/agent-projects/<proj> --from-stage voice  # iterate one stage
```

Full design, handoff schemas and token rationale:
**[orchestration/README.md](orchestration/README.md)**. `setup.sh`
installs the role agents into `~/.config/opencode/agents/`
(`--skip-agents` to opt out).

## Per-skill setup notes

Most skills are pure instructions (`SKILL.md` + references) and work the
moment the agent restarts. These need more:

| Skill | Needs | Notes |
|---|---|---|
| `bang-motion` | Browser + internet to watch (GSAP/fonts via CDN). Optional: Node for `scripts/snap.mjs` frame checks and `scripts/export-frames.mjs` MP4 export (installs puppeteer + ffmpeg), `scripts/vo-pauses.html` instead of ffmpeg for voice-over timing. | Deliverable is one `index.html`; never needs `npm install` just to watch. `./setup.sh --deps` installs puppeteer. |
| `vox-explainer` | **Paid API**: `ATLASCLOUD_API_KEY` env var (atlascloud.ai, ~$3–8 per 60 s film), `ffmpeg`/`ffprobe` **with libass**, Python 3.10+ + `requests`. | Pipeline: script → xAI TTS voiceover → Seedream keyframes → Gemini Omni animation → MiniMax music → ffmpeg assembly. The author's ffmpeg has no `libx264`; `libopenh264` works as the H.264 substitute. |
| `claude-drawing` | Python + `numpy` + `Pillow` (`./setup.sh --deps`, or `pip install --user numpy Pillow`), a CJK font for Chinese titles (Noto CJK on Linux; or `INKPAINT_FONT=/path/to/font`). No GPU/API key. | 83 programmatic painting styles in `lib/`; try `python3 examples/moon_river.py out.png --stages stages/`. |
| `directing-stickman-videos` | Node + ffmpeg (its Code Engine renders locally; upstream repo is large — the installer clones it whole). | Was ~770 MB on the author's disk including `assets/` + `node_modules` (excluded here, reinstall with `npm install` in the skill folder if the code engine complains). |
| `huashu-design` | Node (for its scripts/demos). | Vendored demos' background-music assets are upstream's; `node_modules` is excluded — run `npm install` in the skill folder if a demo script needs it. |
| `video-decompiler` | Its own Python venv (`~/.venvs/video-decompiler`, see its `SKILL.md` `vd doctor` step) and the `raea` CLI ≥ 0.1.1. | `library/` (22 MB of worked examples/fonts) is vendored because the skill uses it at runtime. |
| `fingerprint` / `swipe-graph` | Node 18+. The installer also creates `fingerprint` and `swipe` commands in `~/.local/bin` (upstream behaviour). Pulling posts needs a raea Pro/Studio sign-in (`swipe login`, or `RAEA_TOKEN`). | Two skills, one upstream repo (`shinyobjectz/raea-skills`). |
| `raea` | The raea CLI/engine (`cargo build --release -p raea-cli` in the raea repo, or its installer — see the skill). | `bevy`/`blender`/`threejs`/`video-decompiler` were installed as raea's repackaged bundles, which is why they're vendored. |
| `bevy` / `blender` / `threejs` | Nothing (guidance + examples). Blender's scripts need Blender 5.2+ inside Blender/MCP. | Vendored repackaged bundles; original licences in each folder (`LICENSE`, `NOTICE` for threejs). |
| `media-use`, `hyperframes*`, `reverse-any-video`, `style-sampling` | HyperFrames CLI/toolchain per those skills' own docs. | From `heygen-com/hyperframes`. |
| `showtime` | See upstream (`FavioVazquez/showtime`). | |
| `mediastudio` | **Personal skill, now complete in this pack** — `vendored/mediastudio/pipeline/` contains the actual automation (`run_pipeline.py`, `compose.py`, its README; outputs/runs excluded). Pipeline: VoiceStudio TTS ∥ MuAPI image generation → ffmpeg MP4. **Voice generation needs the VoiceStudio app** (local TTS + voice cloning/design, [debpalash/VoiceStudio](https://github.com/debpalash/VoiceStudio), [voicestudio.sh](https://voicestudio.sh)): the setup script checks for it and registers its MCP server (`http://127.0.0.1:3900/mcp`, backup made) in the OpenCode config; pass `--install-voicestudio` to download the latest Linux AppImage (~190 MB) to `~/.local/bin/VoiceStudio`, or `--skip-voice` to skip the check. Launch the app once and accept the OmniVoice model licence in its Model Catalogue. Image backend: MuAPI (`MUAPI_API_KEY` env, or the `muapi` MCP config — never commit either) with automatic fallback to the free, keyless Pollinations tier; optional `POLLINATIONS_TOKEN` removes its rate limit. |
| `grok-cli` | The local `grok` CLI (xAI) installed and logged in. | Personal wrapper skill; vendored as-is. |
| `loop` | — | Grok built-in; **not installed** by this pack. |

Environment variables used across skills: `ATLASCLOUD_API_KEY` (vox),
`MUAPI_API_KEY` (mediastudio paid images; its free Pollinations fallback
needs none, optional `POLLINATIONS_TOKEN`), `RAEA_TOKEN` (fingerprint/swipe),
`INKPAINT_FONT` (claude-drawing titles).
**This pack contains no secrets.** In particular, agent config files
(`~/.config/opencode/opencode.json`, MCP tokens, …) are never copied —
set those up per-tool on the new machine.

---

## Updating & uninstalling

```bash
cd agent-skills-pack && git pull
./setup.sh --force        # reinstalls everything; old copies become <id>.bak.<time>
```

To update a single skill from its upstream: `./setup.sh --only <id> --force`.

Uninstall:

```bash
rtk init -g --uninstall                       # remove RTK hooks/plugin (if installed)
rm -rf ~/.agents/skills/<id>                  # per skill; the OpenCode/Claude links dangle harmlessly — delete them too:
rm -f  ~/.config/opencode/skills/<id> ~/.claude/skills/<id>
# RTK binary itself: rm ~/.local/bin/rtk
```

## Adding new skills to the pack

If the new skill was installed with the skills CLI, it's probably already in
`~/.agents/.skill-lock.json` and `scripts/build_pack.py` will pick it up
(re-running it regenerates `manifest.json`, `CATALOG.md` and `vendored/`):

```bash
python3 scripts/build_pack.py     # on a machine with the skills installed
git add -A && git commit -m "Add <skill>"
```

Hand-installed skills (cloned into `~/Downloads` then symlinked, like
`bang-motion`) need one entry in the `ADDITIONS`/`LOCAL_TO_GITHUB`/
`VENDORED` tables at the top of `scripts/build_pack.py` — that table is the
human-readable record of where each skill came from. Repackaged bundles
(someone else's router + copied sub-skills, like raea's) belong in
`VENDORED`, with their `LICENSE`/`NOTICE`/`UPSTREAM.md` kept intact.

## Repository layout

```
README.md          this file
CATALOG.md         generated table of all 40 skills (source, description)
manifest.json      machine-readable skill list the installers consume
bootstrap.sh       one-command full setup: prints the model plan, then runs setup.sh --deps --install-voicestudio (also works via curl)
setup.sh           Linux/macOS installer (flags in --help)
install.ps1        Windows installer (mirrors setup.sh; copy-based)
orchestration/
  orchestrate.py   split-load multi-model pipeline (director/collector/voice/builder/evaluator)
  agents/          the four role-agent definitions setup.sh installs
  models.example.json  per-role model ids (copy to models.json and edit)
  README.md        design: roles, token economy, quality gates
scripts/
  build_pack.py    regenerate manifest.json / CATALOG.md / vendored/
vendored/          the 7 skills that cannot be re-cloned (see catalog)
LICENSE            MIT for this pack's own code/docs (see note inside)
```

## Licences & attribution

This pack's own scripts and docs are MIT (see `LICENSE`). **Third-party
skills keep their own licences**: the 32 GitHub-sourced skills are fetched
from their upstream repositories at install time and remain under those
repos' terms; vendored bundles ship their original `LICENSE`/`NOTICE`
files (bevy-skills MIT, blender-skills MIT,
awesome-gamedev-agent-skills Apache-2.0, video-decompiler MIT with
per-asset terms in its `NOTICE`). The two personal skills (`grok-cli`,
`mediastudio`) and `ultimate-video-editor` are included as the author
had them locally; check the folder before reusing them elsewhere.
Upstream repos per skill: see `manifest.json` and `CATALOG.md`.

## Troubleshooting

- **Skill not appearing in the agent** — restart the agent (skills load at
  startup), then check `~/.agents/skills/<id>/SKILL.md` exists and is
  readable; for OpenCode also `opencode plugin list` applies to RTK only.
- **`rtk gain` fails / "not a rtk command"** — you have the wrong `rtk`
  (Rust Type Kit). Uninstall it (`cargo uninstall rtk`) and reinstall this
  pack's RTK step.
- **RTK not taking effect** — the OpenCode plugin/`rtk hook claude` only
  activate after an agent restart; `rtk init -g --opencode --show` audits
  the wiring.
- **A GitHub skill fails to clone / subpath missing** — upstream repos
  move; update its `repo`/`subpath`/`ref` in `manifest.json` (or fix the
  tables in `scripts/build_pack.py` and regenerate).
- **Windows symlink issues** — the default PowerShell flow copies files;
  `-Link` (junctions) is opt-in.
- **`vox-explainer` subtitle/encode errors** — your ffmpeg needs libass
  (`ffmpeg -filters | grep subtitles`) and an H.264 encoder; if there's no
  `libx264`, use `-c:v libopenh264` as the reference recipes suggest
  swapping encoders.
