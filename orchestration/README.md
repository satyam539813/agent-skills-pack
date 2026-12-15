# Split-load orchestration — one model per job, not one model for everything

The default way agents make video puts **everything in one model's
context**: it decides the story, reads/searches assets, writes voice
lines, writes code, renders, fixes — every token of every stage stays
in that conversation and is re-read on every turn. This pipeline
splits the work so each model only ever sees its own small slice:

| Stage | Who | Model type | Reads | Writes (handoff) | LLM tokens |
|---|---|---|---|---|---|
| 1. Director | agent `director` | strongest available | topic only | `brief.md`, `script.json` | its reply + script |
| 2. Collector | agent `collector` | cheapest fast | `script.json` only | `assets.json` | tiny JSON lists |
| 2b. Fetch | code (`orchestrate.py`) | — | `assets.json` | `frames/beat_NN.jpg` (MuAPI `flux-schnell` or free Pollinations) | **0** |
| 3. Voice | code (`orchestrate.py`) | local OmniVoice via VoiceStudio REST | `script.json` narration | `audio/vo/*.wav`, `vo_durations.json`, `audio/vo_full.wav` | **0** |
| 4. Builder | agent `builder` (or code) | strong coding model, or none | `script.json` + `assets.json` + durations + `frames/` | `index.html` (animation) or `final/film.mp4` (ffmpeg) | assembly only |
| 5. Evaluator | agent `evaluator` | vision-capable, ideally a different family than the builder | `qc_metrics.json`, contact sheet / frames, script, durations | `qc_report.json` scores + verdict + routed fixes | judgement only |

Handoffs are **files in the project directory**, never chat history.
Each LLM stage is a fresh headless `opencode run` session
(`--agent <role> --model <role-model>`) in that directory; the
orchestrator itself only passes file names, validates outputs, and
prints a per-role token table at the end (`usage.json` in the project).

## Quality is protected, not traded away

- The **director** is the one stage allowed to spend: it uses your
  strongest model and owns script quality (vox arc, one idea per beat).
- The **evaluator** is independent (ideally a different model family
  than the builder) and only judges evidence: code-measured loudness /
  silence / drift / frame extraction first (0 tokens), then it looks
  at **one contact-sheet image** plus metrics — not the whole video
  transcript of tool logs.
- A fail routes to the **owning stage only**: wrong words → director,
  weak images → collector, voice flaws → voice, assembly/sync →
  builder. `--fix-loops 1` re-runs just that stage (+ downstream) and
  re-evaluates; earlier stages' tokens are never respent.
- Iterate on one beat cheaply:
  `python3 orchestrate.py --project-dir <proj> --from-stage voice`

## Run it

```bash
cd agent-skills-pack
cp orchestration/models.example.json orchestration/models.json   # edit 3-4 model ids: `opencode models` lists yours
python3 orchestration/orchestrate.py --topic "How container ports work" --length 60
# cheapest reliable film (no builder LLM at all):
python3 orchestration/orchestrate.py --topic "..." --builder-mode ffmpeg
# preview the split + resolved models, spends nothing:
python3 orchestration/orchestrate.py --topic "..." --dry-run
```

Per-role models resolve: CLI (`--director-model` …) > env
(`ORCH_DIRECTOR_MODEL`, `ORCH_COLLECTOR_MODEL`, `ORCH_BUILDER_MODEL`,
`ORCH_EVALUATOR_MODEL`) > `models.json` > OpenCode default.
`setup.sh` installs the four agent definitions into
`~/.config/opencode/agents/` (and the orchestrator copies them into
each project, so `opencode run` finds them either way).

Requirements beyond the pack setup: VoiceStudio running on
`127.0.0.1:3900` for the voice stage (see pack README; OmniVoice model
licence acceptance on first launch), `ffmpeg`/`ffprobe`, and
`MUAPI_API_KEY` only if you want paid MuAPI frames instead of the free
Pollinations fallback.

Project layout (one folder per film, resumable at any stage):

```
<project>/
├── brief.md  script.json  assets.json  assets_fetched.json
├── frames/beat_NN.jpg
├── audio/vo/beat_NN.wav  audio/vo_full.wav  vo_durations.json
├── index.html            (animation mode)  OR  final/film.mp4 (ffmpeg mode)
├── qc/qc_metrics.json  qc/contact_sheet.jpg  qc/frames/
├── qc_report.json  usage.json  prompts.log
└── .opencode/agents/     (role definitions, copied per project)
```
