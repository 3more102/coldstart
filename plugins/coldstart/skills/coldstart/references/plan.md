# Plan JSON

`{"ref":"HEAD","steps":[{"label":"Run the smoke test","argv":["python","smoke.py"],"timeout_s":20}]}`

- `ref` is one revision in the already available local Git project.
- Each step has a label, a nonempty array of arguments, and a timeout in seconds.
  No shell strings, interpolation, pipelines, aliases, or environment assignments
  are interpreted. Split approved commands into sequential executable steps.
- The engine runs each step from the export root. It drops inherited application
  credentials by passing an allowlisted environment and temporary HOME/TMP.
  It still uses host binaries and is not a security boundary; it does not prevent
  trusted commands from accessing host files or the network.
- Without `--execute`, ColdStart previews the commit and steps only. With it,
  ColdStart archives committed files from that revision. Untracked and ignored
  files, submodules, symlinks and Git metadata are not provided. Unsupported
  archive paths, links, and oversized snapshots fail instead of being followed.
- Report files do not capture program output. They include step arguments, so
  make a clean plan without tokens, secrets, or private URLs before sharing it.
- Exit status: 0 all checks passed or successful plan-only run; 1 a step failed;
  2 invalid plan, unavailable Git snapshot, or report path problem.
