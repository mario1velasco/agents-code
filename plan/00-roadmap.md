# agent-waves · Roadmap

## Goal

**agent-waves** is a small orchestrator for coding agents built on the Claude Agent SDK. It takes a written plan published as a GitHub issue and turns it into a pull request:

1. an **Architect** designs the change and writes the plan (`/plan`);
2. a **Planner** splits it into small, verifiable **contracts**;
3. **workers** run the contracts in parallel, in their own git worktree;
4. the code — not the agent — **verifies** each contract (allowed files plus a quality gate) and makes one commit per contract;
5. a human approves and opens the PR.

It includes a web panel to talk to agents, watch every tool call, stop or continue them, and see tokens and cost per agent.

Who it is for:

- **Me**, as a tool for my own repositories.
- **Recruiters and reviewers**, as a portfolio piece. It must be easy to try (a simulation mode that needs no API key), easy to read (a small, typed, tested package) and easy to defend line by line.

## Ground rules

- **Written from scratch.** The functional reference is *EBIS Agents* (Exercise 4 material, Topic 11 · Session 3 of the EBIS master), used only to know *what* the tool must do. No files, code blocks, prompts or HTML are copied from it. The README credits the inspiration.
- **English** for code, identifiers, README, docs and commits (Conventional Commits).
- **One phase = one ticket.** Each phase is planned with `plan-ticket` (user story and acceptance criteria) and built test-first with `tdd`, one acceptance criterion per red → green cycle.
- **Every phase ends with something demonstrable**, written in its *Done when* line.
- **No real model in tests.** The SDK sits behind an interface. Tests use a fake runner, and only a few tests marked `live` call the real model.
- **Cost is a feature.** Every agent has a turn cap and a dollar cap, and the panel always shows tokens and cost.

## Context (measured in the repository, 2026-12-23)

- The repository was created for Exercise 4 with `uv init --package`. Package `mi-proyecto` (`src/mi_proyecto/__init__.py`, a hello world), Python 3.12, `pytest` as the only dev dependency.
- The `CLAUDE.md`, `.claude/skills/plan/SKILL.md` and `plan/TODO.md` files come from the course material (`para_tu_repo/`) and are written in Spanish.
- GitHub: `mario1velasco/ebis-orquestacion-ejercicio-4-repo-agentes`, private. Issue #1 («Probar gh») is closed.
- The functional reference, EBIS Agents, uses:
  - `claude-agent-sdk==0.2.190`, FastAPI, uvicorn and Pydantic;
  - a single 1,293-line script, a 611-line HTML page and a bash quality gate (ruff, basedpyright strict, pytest).

## Prerequisite · Exercise 5

Exercise 5 runs **in this repository, as it is now**. It uses the course `CLAUDE.md` and `/plan` skill and the `mi-proyecto` package:

1. `/plan` designs an invoices module and publishes it as issue #2.
2. EBIS Agents dispatches it.
3. A PR closes it.

It has to happen **before Phase 0** for two reasons:

- Phase 0 replaces those files.
- Dispatching an issue makes EBIS Agents commit its own gate files (`scripts/gate.sh`, `ruff.strict.toml`, `pyrightconfig.strict.json`). Phase 0 replaces them with our own.

The repository history keeps the exercise as the starting point of the project.

**Done when:** the Exercise 5 PR is merged, `uv run pytest -q` is green on `main` and issue #2 is closed.

## Feature parity with the reference

| Capability of the reference | Phase |
|---|---|
| One SDK session per agent (`ClaudeSDKClient`); cost and tokens from `ResultMessage` | 1 |
| Roles: four read-only reviewers, a General agent with skills and subagents, Planner, Worker | 1 |
| Hooks: block `rm`, confine to the working folder, restrict writes to the contract files, report every tool call | 2 |
| Concurrency cap (semaphore), continue, stop (`interrupt`), close, subagents attached to their parent | 3 |
| Repository audit: four reviewers in parallel | 3 |
| HTTP API and the launcher that creates and cleans the agents' worktree | 4 |
| Web panel: conversations, chat, agent card, skills and hooks | 5 |
| Accounts: subscription or API key detection, 5-hour and 7-day usage windows, rotation at 90 % | 6 |
| GitHub issues through `gh`; repository skills; files to copy into a target repository | 7 |
| Planner with JSON-schema output, aligned with the plan's task table; dependencies; `STATE.md` | 8 |
| Wave: worktree per issue, up to four workers, cheap checks first, gate, one commit per contract, one retry with more effort | 9 |
| Pull request (`Closes #N`) or local `--no-ff` merge | 10 |
| Simulation mode with no model and no cost | 11 |

## Beyond parity

These are the parts that make the project mine, and the ones worth talking about in an interview:

- **A package, not a script.** Small modules with one job each (hooks, sessions, workflow, GitHub, API), instead of one 1,300-line file.
- **Tests and CI.** Pure functions for hooks, parsing and scheduling are covered by unit tests; the fake runner covers the flows. GitHub Actions runs everything without an API key.
- **Strict typing.** The project passes its own quality gate (ruff and basedpyright strict).
- **Real multiple accounts.** Accounts are configured from `.env`, for example a university API key and spare keys. The reference only has one real account; the others are demo cards.
- **Optional:** runs and costs persisted in SQLite, so the history survives a restart.

## Target layout (first draft, refined in Phase 0)

```
src/agent_waves/
  roles.py        roles: system prompt, tools, default model
  runner.py       AgentRunner protocol; SdkRunner (real) and FakeRunner (tests, simulation)
  hooks.py        pure decisions (rm, folder, contract) + SDK hook adapters
  sessions.py     Run model and state machine, mailbox, semaphore, subagents
  accounts.py     accounts, auth detection, usage windows, rotation
  github.py       gh wrapper: auth check, issues, PR
  gitops.py       worktrees, touched files, undo, commit
  workflow/
    plan.py       task table parsing, contracts, dependency graph
    wave.py       continuous dispatch, verification, retry, state file
    gate.py       running the quality gate
  api.py          FastAPI app
  web/            static panel (HTML, CSS, JS)
  cli.py          `waves serve | ask | clean`
templates/target_repo/   CLAUDE.md, /plan skill, plan/TODO.md, quality gate
tests/
```

## Phases

### Phase 0 · Foundations

- **Rename** the repository to `agent-waves`: the GitHub repository with `gh repo rename`, which redirects the old URL; the local folder; and the remote URL. Before that, stop EBIS Agents and run `git worktree repair`.
- **Rename the package** from `mi-proyecto` to `agent-waves` (`src/agent_waves/`), with a `waves` CLI entry point.
- **Decide what happens to the Exercise 5 invoices module:** move it to `examples/` or remove it.
- **Replace the course files** with my own English versions: `CLAUDE.md`, the `/plan` skill, the quality gate and its configuration.
- **Tooling:** ruff and basedpyright strict, pytest with a `live` marker, GitHub Actions (lint, types, tests), MIT license, README skeleton.

**Done when:** CI is green on `main`, and `uv run waves --help` works.

### Phase 1 · One agent

- `AgentRunner` protocol with two implementations:
  - `SdkRunner`, which wraps `ClaudeSDKClient`;
  - `FakeRunner`, scripted, for tests.
- Roles: the four reviewers (read-only tools), General (tools, skills, subagents), Planner and Worker.
- Agent options: permission mode with no prompts, working directory, model, turn cap, dollar cap.
- Usage: tokens and cost read from the result message.

**Done when:** `waves ask "Summarise this repository"` answers and prints tokens and cost.

### Phase 2 · Hooks

- Pure decision functions:
  - block `rm`;
  - block paths outside the working folder (absolute paths, `~`, `..`, including inside Bash commands);
  - block writes outside the contract's file list.
- Each decision has a reason that the agent reads.
- SDK adapters for `PreToolUse` and `PostToolUse`; an event log per run (tool, blocked, message, end).

**Done when:** an agent asked to delete a folder is blocked, and the event log shows why. The decision functions have unit tests for every rule.

### Phase 3 · Many agents

- A `Run` model: role, task, model, account, state, tokens, cost, time, events, chat.
- States: queued → working → waiting → closed | error.
- A concurrency semaphore (default 4) and a mailbox per run: *continue* sends a new message to the same session, *stop* interrupts, *close* ends it, and an idle timeout closes it.
- Subagents: `SubagentStart` and `SubagentStop` hooks attach each subagent to its parent run.
- Repository audit: the four reviewers in parallel.

**Done when:** `waves audit` runs four reviewers, never more than the cap at once, and prints each report with its cost.

### Phase 4 · API and worktree

- FastAPI endpoints: state, launch, continue, stop, close, audit.
- Launcher (`waves serve <repo>`):
  1. creates the agents' worktree and branch;
  2. adds it to `.git/info/exclude`;
  3. starts the server.
- `waves clean <repo>` removes the worktree and its branch.
- The agents never work in the user's checkout.

**Done when:** a full conversation can be driven with `curl`, and `git status` in the target repository stays clean.

### Phase 5 · Web panel

- A static single-page panel with its own design, polling the API:
  - a sidebar with conversations, grouped by issue or audit;
  - the chat with tool calls inline;
  - an agent card with account, state, tools, blocks, tokens, cost and time;
  - repository skills, active hooks and working folder;
  - stop, continue and close buttons;
  - a model picker.

**Done when:** a screenshot or GIF of a real conversation goes in the README.

### Phase 6 · Accounts

- **Auth detection:** subscription (Pro, Max) or API key, reported by Claude Code when a session starts.
- **Usage windows** (5 hours and 7 days) from rate-limit events.
- **Accounts configured in `.env`:** the local Claude Code login, API keys, or another config directory. The `.env` stays out of git, and no key is ever logged or shown.
- **Rotation:** new agents move to the next account when the current one passes 90 % of its window.

**Done when:** the card shows *API key* or *Subscription* correctly. With two accounts and a low test limit, new agents rotate.

### Phase 7 · GitHub

- A `gh` wrapper: auth check with a clear fix when missing, list and reload open issues.
- Read the target repository's skills from `.claude/skills/`.
- `templates/target_repo/`: what a user copies into their repository (`CLAUDE.md`, `/plan`, `plan/TODO.md`, the quality gate), all written by me.

**Done when:** the panel lists the open issues of the target repository and its `/plan` skill.

### Phase 8 · Planner and contracts

- The Planner (read-only) returns contracts as JSON, enforced with a JSON schema and validated with Pydantic.
- If the issue has a *Design and tasks* table, the result is aligned with it: one contract per row, same files, effort and dependencies.
- **Dependency graph:** topological order; cycles are rejected with a clear message.
- **Contract files** in `.workflow/tasks/`, plus a `STATE.md` file (backlog, in progress, done, blocked). `.workflow/` is never committed.

**Done when:** dispatching an issue shows its contracts in the panel and writes them to `.workflow/`. Parsing and the graph have unit tests.

### Phase 9 · Wave

- One worktree and branch per issue (`feat/issue-N`), with the quality gate installed on the first dispatch.
- **Continuous dispatch:** up to four workers. When one finishes, the next unblocked contracts start.
- **Verification by code, cheapest first:**
  1. touched files ⊆ allowed files (anything else is undone);
  2. the gate on the contract's files;
  3. one commit per contract (Conventional Commits).
- **Failures:** one retry with the gate errors and one more effort level; after that, *redesign* and stop. A worker answering `BLOCKED` stops the wave.

**Done when:** an issue on a demo repository ends with one commit per contract, each with `GATE: PASS`. A forced gate failure shows the retry.

### Phase 10 · Integration

- **Open a PR:** push the branch, then `gh pr create`, with `Closes #N` and one line per contract and commit. It is the only push in the flow, and it needs a click.
- **Or merge locally** with `--no-ff`. This is refused if the main checkout has uncommitted changes.
- Remove the issue worktree and branch after merging.

**Done when:** a real PR on the demo repository closes its issue when merged.

### Phase 11 · Simulation mode

- `waves serve --mock`: the `FakeRunner` with sample issues, plausible tool calls, one forced retry, a blocked command and a subagent.
- No model, no network, no cost. A speed factor makes demos short.

**Done when:** anyone can clone the repository, run one command and watch a full issue → contracts → wave → PR-ready flow.

### Phase 12 · Showcase

- **README in English:**
  - what it is and why;
  - an architecture diagram;
  - a GIF;
  - a quick start for both simulation and real use;
  - design decisions;
  - measured costs of a real run;
  - credits.
- **A public demo repository** with issues and PRs made by the agents, linked from the README.
- Release `v0.1.0`, and the repository made public.

**Done when:** the repository is public and its link is ready for the CV.

## Open decisions (each one settled in its phase ticket)

- **Invoices module from Exercise 5** (Phase 0): `examples/` or removed.
- **CLI library** (Phase 0): `argparse` (no dependency) or Typer.
- **Panel front end** (Phase 5): vanilla JS, or a light library such as htmx or Alpine.
- **Persistence** (optional, after Phase 10): in memory, as the reference does, or SQLite.

## Risks

- **API cost.** Real runs spend money, so every agent has a dollar cap. Tests never call the model, except those marked `live`.
- **SDK changes.** `claude-agent-sdk` moves fast. The version is pinned, and everything SDK-specific lives in `runner.py` and the hook adapters.
- **Platforms.** Linux, macOS and WSL only, the same as Claude Code with worktrees and bash.
