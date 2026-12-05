# ColdStart
**Works on your machine. Does it work on mine?**

ColdStart is a Codex skill and deterministic local checker that audits a
project's onboarding instructions from a committed Git export. It replays
trusted steps in order, stops at the first blocker, and writes an auditable
report with the tested commit, environment and steps that did not run.

## Watch the 26-second demo

[![ColdStart demo: a clean run fails before the config step is documented and passes afterward](demo/coldstart-demo-cover.png)](https://raw.githubusercontent.com/3more102/coldstart/main/demo/coldstart-demo.mp4)

[Watch or download the MP4](https://raw.githubusercontent.com/3more102/coldstart/main/demo/coldstart-demo.mp4). The video uses real runs from commit `0140175` on the bundled example.

## Install locally
From a clone of this repo, run:
```sh
codex plugin marketplace add .
codex plugin add coldstart@coldstart-lab
```
Open a new Codex session and ask: “Use $coldstart to check this repo's
quickstart from a clean export. Show me the first blocker and a minimal fix.”

## Try the before-and-after demo
Requires Git and Python 3.10+, with `python3` on your PATH. The demo is free
of external dependencies. Run it from a committed checkout:

```sh
python3 plugins/coldstart/skills/coldstart/scripts/check.py . demo/before.json cold-before --execute
python3 plugins/coldstart/skills/coldstart/scripts/check.py . demo/after.json cold-after --execute
```

The first run **fails** (exit 1) because the quickstart omitted creating the
local config. The second **passes** because it documents that step. Open
`cold-before/coldstart.md` and `cold-after/coldstart.md` to compare.

Without `--execute`, ColdStart only prepares the plan report. Only run
trusted commands that you have reviewed and authorized. A Git export is
not a VM or container: it excludes working-copy state, not installed OS
dependencies or network access. Command outputs are not stored; report
files do contain command arguments, so do not put secrets in a plan.

## Test

```sh
python3 -m unittest discover -s tests -v
```
