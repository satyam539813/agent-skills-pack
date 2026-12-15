#!/usr/bin/env python3
"""Regenerate manifest.json + CATALOG.md + vendored/ from a machine that
already has the skills installed (e.g. the author's Fedora workstation).

Sources of truth, in order:
  1. ~/.agents/.skill-lock.json   (skills CLI lockfile: upstream repo,
     subpath and commit for everything it installed)
  2. OVERRIDES below              (skills installed by hand: local clones
     whose GitHub upstream is known, the Dec-2026 additions, and the
     repackaged raea bundles that are vendored instead of cloned)

Vendored skills are copied verbatim except .git/, node_modules/,
__pycache__/ and *.pyc. Run from anywhere:

    python3 scripts/build_pack.py [--home DIR]

--home defaults to $HOME. Output is written next to this script's parent.
"""
import argparse
import json
import re
import shutil
import subprocess
from pathlib import Path

HOME = Path.home()
ROOT = Path(__file__).resolve().parent.parent

IGNORE = shutil.ignore_patterns(
    ".git", "node_modules", "__pycache__", "*.pyc", ".DS_Store", "*.egg-info"
)

# Skills installed from a local clone in ~/Downloads whose GitHub upstream
# is known. (id -> repo, subpath inside the repo)
LOCAL_TO_GITHUB = {
    "bb-video": ("https://github.com/BubbleBrainBB/BB-Video.git", "skills/bb-video"),
    "cinematic-film": ("https://github.com/Moh4696/cinematic-skill.git", "skills/cinematic-film"),
    "directing-stickman-videos": (
        "https://github.com/doorlessai/stickman-video-director.git",
        "skills/directing-stickman-videos",
    ),
    "huashu-art-motion": ("https://github.com/alchaincyf/huashu-art-motion.git", "."),
    "showtime": ("https://github.com/FavioVazquez/showtime.git", "skills/showtime"),
}

# Skills added by hand (git clone into ~/Downloads, then symlinked).
# (id -> repo, subpath, packaging notes)
ADDITIONS = {
    "bang-motion": ("https://github.com/bangtutorial/bang-motion.git", ".", "v1.19.0; optional puppeteer deps"),
    "vox-explainer": ("https://github.com/CK42BB/vox-explainer-skill.git", ".", "needs ATLASCLOUD_API_KEY"),
    "claude-drawing": ("https://github.com/cloveric/claude-drawing-skill.git", ".", "needs numpy + Pillow; examples/ is ~150MB of samples, installer skips it via .packignore"),
    "cinema-dna-21x9x3": ("https://github.com/dacnay816y62-hub/cinema-dna-21x9x3.git", ".", ""),
    "huashu-design": ("https://github.com/alchaincyf/huashu-design.git", ".", "skip node_modules at install"),
    # fingerprint + swipe-graph ship together upstream; its install.sh also
    # drops `fingerprint`/`swipe` wrapper commands into ~/.local/bin.
    "fingerprint": ("https://github.com/shinyobjectz/raea-skills.git", "skills/fingerprint", "special: bin-wrappers"),
    "swipe-graph": ("https://github.com/shinyobjectz/raea-skills.git", "skills/swipe-graph", "special: bin-wrappers"),
    "raea": ("https://github.com/shinyobjectz/raea-skills.git", "skills/raea", "needs the raea CLI/engine from the same repo family"),
}

# Repackaged bundles (raea's plugin ships router SKILL.md + pack/ copies of
# other people's skills) and personal/local-only skills. These cannot be
# recreated by cloning an upstream repo, so they are vendored verbatim.
# (id -> path relative to $HOME on the author's machine, upstream, licence)
VENDORED = {
    "bevy": (".claude/skills/bevy", "https://github.com/chrisgliddon/bevy-skills", "MIT"),
    "blender": (".claude/skills/blender", "https://github.com/EL4CTEO/blender-skills", "MIT"),
    "threejs": (".claude/skills/threejs", "https://github.com/gamedev-skills/awesome-gamedev-agent-skills", "Apache-2.0"),
    "video-decompiler": (".claude/skills/video-decompiler", "https://github.com/JimGHTB12/video-decompiler", "MIT (library/ assets: see vendored NOTICE)"),
    "grok-cli": (".config/opencode/skills/grok-cli", "local/personal — wraps the local `grok` CLI", "personal"),
    "mediastudio": (".config/opencode/skills/mediastudio", "local/personal — skill text + pipeline code (vendored into pipeline/ from ~/Downloads/mediastudio); needs VoiceStudio (https://github.com/debpalash/VoiceStudio) and MuAPI or the free Pollinations backend", "personal"),
    "ultimate-video-editor": (".config/opencode/skills/ultimate-video-editor", "local copy, no single upstream found", "see vendored folder"),
}

# Per-repo paths the installer should skip when copying a cloned skill
# (keeps installs identical to the author's machine without the bloat).
PACKIGNORE = {
    "claude-drawing-skill": ["examples/*.jpg", "examples/*.gif"],
}

# mediastudio's automation is a separate project on the author's machine
# (~/Downloads/mediastudio). Its three source files are vendored into
# vendored/mediastudio/pipeline/ and the SKILL.md copy is patched to point
# at pipeline/ instead of the author's absolute path. The VoiceStudio app
# itself is NOT vendored (189MB AppImage, own licence) — setup.sh can
# download it from upstream on request (--install-voicestudio).
MEDIASTUDIO_PROJECT = "Downloads/mediastudio"
MEDIASTUDIO_FILES = ["run_pipeline.py", "compose.py", "README.md"]


def vendor_mediastudio_pipeline(home: Path, dst: Path) -> None:
    src_dir = home / MEDIASTUDIO_PROJECT
    out = dst / "pipeline"
    out.mkdir(parents=True, exist_ok=True)
    for name in MEDIASTUDIO_FILES:
        f = src_dir / name
        if f.is_file():
            shutil.copy2(f, out / name)
        else:
            print(f"WARN mediastudio pipeline file missing, skipping: {f}")
    patches = [
        ("The automation lives in `~/Downloads/mediastudio/`:",
         "The automation lives in the `pipeline/` folder next to this file\n"
         "(vendored with this skill in agent-skills-pack; the author's\n"
         "original copy is at `~/Downloads/mediastudio/`):"),
        ("python3 ~/Downloads/mediastudio/run_pipeline.py",
         "python3 <this-skill-dir>/pipeline/run_pipeline.py"),
        ("~/Downloads/mediastudio/\n├── runs/", "<pipeline-dir>/\n├── runs/"),
    ]
    skill_md = dst / "SKILL.md"
    if skill_md.is_file():
        txt = skill_md.read_text(errors="ignore")
        for old, new in patches:
            txt = txt.replace(old, new)
        skill_md.write_text(txt)
    pipe_readme = out / "README.md"
    if pipe_readme.is_file():
        txt = pipe_readme.read_text(errors="ignore")
        txt = txt.replace("python3 ~/Downloads/mediastudio/run_pipeline.py",
                          "python3 pipeline/run_pipeline.py")
        txt = txt.replace("python3 ~/Downloads/mediastudio/compose.py",
                          "python3 pipeline/compose.py")
        pipe_readme.write_text(txt)


# Grok's own synced skill: present on the author's machine, not portable.
BUILTIN_EXCLUDED = {
    "loop": "Grok built-in ( ~/.grok/managed-skills ), synced by Grok itself; not installed by this pack.",
}


def canonical_dir(home: Path, skill_id: str) -> Path | None:
    for base in (".agents/skills", ".claude/skills", ".config/opencode/skills"):
        p = home / base / skill_id
        if (p / "SKILL.md").is_file():
            return p.resolve() if p.exists() else p
    return None


def description_of(skill_dir: Path | None, fallback: str = "") -> str:
    if skill_dir is None:
        return fallback
    f = skill_dir / "SKILL.md"
    if not f.is_file():
        return fallback
    txt = f.read_text(errors="ignore")[:4000]
    m = re.search(r"^description:\s*(.+)$", txt, re.M)
    if not m:
        return fallback
    d = re.sub(r"\s+", " ", m.group(1)).strip().strip('"')
    first = d.split(". ")[0]
    return (first[:180] + ("…" if len(d) > 180 else "")) if first else d[:180]


def git_head(path: Path) -> str:
    try:
        return subprocess.run(
            ["git", "-C", str(path), "rev-parse", "HEAD"],
            capture_output=True, text=True, timeout=10,
        ).stdout.strip()
    except Exception:
        return ""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--home", default=str(HOME))
    args = ap.parse_args()
    home = Path(args.home).expanduser()

    skills: dict[str, dict] = {}

    lock_path = home / ".agents" / ".skill-lock.json"
    lock = json.loads(lock_path.read_text()) if lock_path.is_file() else {"skills": {}}
    for sid, meta in lock.get("skills", {}).items():
        sub = str(Path(meta.get("skillPath", "")).parent) if meta.get("skillPath") else "."
        if meta.get("sourceType") == "github" and meta.get("sourceUrl"):
            skills[sid] = {
                "id": sid,
                "source_type": "github",
                "repo": meta["sourceUrl"],
                "subpath": sub,
                "ref": meta.get("commit", ""),
                "notes": "",
            }
        elif sid in LOCAL_TO_GITHUB:
            repo, subpath = LOCAL_TO_GITHUB[sid]
            skills[sid] = {
                "id": sid,
                "source_type": "github",
                "repo": repo,
                "subpath": subpath,
                "ref": "",
                "notes": f"author installed from a local clone (~/Downloads/{Path(meta.get('source', '')).name}); upstream mapped manually",
            }
        else:
            skills[sid] = {
                "id": sid,
                "source_type": "vendored",
                "repo": "",
                "subpath": ".",
                "ref": meta.get("commit", ""),
                "notes": f"author installed from local path ~/Downloads/{Path(meta.get('source', '')).name}",
            }

    for sid, (repo, subpath, notes) in ADDITIONS.items():
        skills.setdefault(sid, {
            "id": sid, "source_type": "github", "repo": repo,
            "subpath": subpath, "ref": "", "notes": notes,
        })

    for sid, (rel, upstream, licence) in VENDORED.items():
        skills[sid] = {
            "id": sid,
            "source_type": "vendored",
            "repo": upstream if upstream.startswith("http") else "",
            "subpath": ".",
            "ref": "",
            "notes": f"vendored from {rel}; upstream: {upstream}; licence: {licence}",
        }

    for sid, reason in BUILTIN_EXCLUDED.items():
        skills[sid] = {
            "id": sid, "source_type": "builtin-excluded", "repo": "",
            "subpath": ".", "ref": "", "notes": reason,
        }

    # Descriptions + vendoring.
    vendored_root = ROOT / "vendored"
    for sid, s in sorted(skills.items()):
        src = canonical_dir(home, sid)
        s["name"] = sid
        s["description"] = description_of(src)
        if s["source_type"] == "vendored":
            if src is None:
                print(f"WARN vendored skill not found on this machine, skipping copy: {sid}")
                continue
            dst = vendored_root / sid
            if dst.exists():
                shutil.rmtree(dst)
            shutil.copytree(src, dst, ignore=IGNORE)
            if sid == "mediastudio":
                vendor_mediastudio_pipeline(home, dst)
            print(f"vendored {sid}: {src} -> {dst}")

    manifest = {
        "pack": "agent-skills-pack",
        "description": "Portable installer pack for the author's AI coding-agent skills (OpenCode / Claude Code / generic Agents).",
        "agents": {
            "canonical": "~/.agents/skills",
            "linked": ["~/.config/opencode/skills", "~/.claude/skills"],
        },
        "packignore": PACKIGNORE,
        "skills": [skills[k] for k in sorted(skills)],
    }
    (ROOT / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"manifest.json: {len(manifest['skills'])} skills")

    # CATALOG.md
    lines = [
        "# Skill catalog",
        "",
        "Generated by `scripts/build_pack.py`. Installable skills: "
        f"{sum(1 for s in skills.values() if s['source_type'] != 'builtin-excluded')} "
        f"({sum(1 for s in skills.values() if s['source_type'] == 'github')} from GitHub, "
        f"{sum(1 for s in skills.values() if s['source_type'] == 'vendored')} vendored), "
        f"plus {len(BUILTIN_EXCLUDED)} built-in excluded.",
        "",
        "| Skill | Source | Repo / location | What it is |",
        "|---|---|---|---|",
    ]
    for s in sorted(skills.values(), key=lambda x: x["id"]):
        loc = s["repo"] or "(vendored in this repo)"
        desc = s["description"].replace("|", "\\|")
        lines.append(f"| `{s['id']}` | {s['source_type']} | {loc} | {desc} |")
    (ROOT / "CATALOG.md").write_text("\n".join(lines) + "\n")
    print("CATALOG.md written")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
