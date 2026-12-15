---
name: Grok CLI (xAI)
description: Use the locally installed xAI Grok CLI (`grok`, also `agent`/`gork`) — the unified Grok Build agent — for headless one-shot prompts, interactive coding sessions, subagents, worktrees, sessions, models, MCP config, cloud agents, and updates on this machine. Use when the user asks to run Grok/xAI, delegate a task to Grok, get a second model's take, or manage Grok sessions/models/login/update.
---

# Grok CLI (xAI)

The unified Grok Build CLI is installed on this machine (verified 2026-12-14).

## Install / update

```bash
curl -fsSL https://x.ai/cli/unified/install.sh | bash   # install or update to latest stable (2.0.21 at time of writing)
grok --version     # e.g. grok 2.0.21 (87734434fd21, public 1.0.112) [unified]
grok update        # subsequent updates via the unified feed channel
grok about         # version, account, tier (this machine: signed in, Free tier)
```

- Binaries: `~/.grok/bin/agent-host` (real binary in `~/.grok/downloads/agent-host-<ver>-linux-x86_64`),
  symlinked as `grok`, `agent`, `gork`, `agent-host` in `~/.grok/bin/` and `~/.local/bin/` (already on PATH).
- The installer verifies the binary's SHA-256 and that it runs as the published version before installing.
- Auth: already signed in on this machine (`grok whoami`, `grok about`). `grok login` / `grok logout` manage it; `--oauth` forces browser loopback login.
- **Free-tier note:** headless agent runs can return `You've hit your usage limit: Premium gives you more Agent usage...` — that is the account quota, not a CLI fault. Report it as-is; do not retry-loop.

## Headless (one-shot) use — preferred for agents

```bash
grok -p "Reply with exactly this word: OK"                       # single turn, plain text to stdout
grok -p "..." --output-format json     # plain|json|streaming-json|streaming-messages-json|stream-json
grok --prompt-file prompt.txt -p       # prompt from file
grok -p "..." -m <MODEL>               # specific model (see `grok models`)
grok -p "..." --max-turns 10           # cap agent turns
grok -p "..." --cwd /path/to/repo      # working directory (+ --add-dir for extra folders)
grok -p "..." --json-schema '<json>'   # structured output
```

Useful flags: `--always-approve`, `--permission-mode default|acceptEdits|auto|dontAsk|bypassPermissions|plan`,
`--allow <RULE>` / `--deny <RULE>` (aliases `--allowedTools`, `--allowed-tools`),
`--tools <list>` / `--disallowed-tools <list>`, `--sandbox enabled|disabled` (or `$GROK_SANDBOX`),
`--system-prompt[-file|-override]`, `--rules`, `--reasoning-effort/--effort`,
`--no-memory`, `--memory-flush`, `--disable-web-search`, `--no-subagents`, `--no-plan`,
`--include-partial-messages`, `--debug` / `--debug-file`.

## Sessions & agents

```bash
grok "initial prompt"                  # interactive TUI session
grok agent "..."                       # run without the interactive UI
grok -c                                # continue most recent session in this cwd
grok -r [SESSION_ID_OR_TITLE]          # resume (--fork-session for a new ID, --restore-code for repo snapshot)
grok -s <UUID> "..."                   # new session with a specific ID
grok sessions                          # list/search/restore sessions
grok export <session>                  # transcript as Markdown
grok --agent <NAME_OR_FILE>            # named agent or agent definition file
grok --agents '<JSON>'                 # inline subagent definitions
grok -w [name] [--worktree-ref <ref>]  # start in a fresh git worktree
grok persist                           # sessions that survive terminal disconnects
```

## Management subcommands

`grok models` (list models), `grok usage` (plan/session usage), `grok inspect` (config discovered for a directory),
`grok mcp` (MCP server config), `grok plugin`, `grok cloud ...` + `grok env ...` (cloud agents),
`grok automations` (declarative automation YAML), `grok clone <repo>` (lazy clone via grove),
`grok doctor` (terminal/clipboard/color check), `grok du` (disk use of `~/.grok`), `grok team`,
`grok trace`, `grok completions <shell>`, `grok dashboard`, `grok wrap <cmd>`, `grok worker`.

Full help: `grok --help`, `grok help <subcommand>`.

## Rules for agent use

- Prefer `grok -p` headless one-shots with `--max-turns` and an explicit `--cwd`; never launch the bare TUI from a script.
- Keep prompts self-contained. For long prompts use `--prompt-file`.
- Treat usage-limit errors as account quota (see above) and surface the message verbatim.
- Update with the curl installer above or `grok update`; binary lands under `~/.grok/downloads/`.
