"""Replay approved quickstart commands from a committed Git export."""
import argparse
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import platform
import re
import shutil
import signal
import subprocess
import tarfile
import tempfile
import time

MAX_FILES = 5000
MAX_BYTES = 64 * 1024 * 1024


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate key in plan")
        result[key] = value
    return result


def label(value, size):
    return isinstance(value, str) and 0 < len(value) <= size and value.isprintable() and bool(value.strip())


def validate(data):
    if not isinstance(data, dict) or set(data) != {"ref", "steps"}:
        raise ValueError("Plan requires ref and steps")
    if not label(data["ref"], 120) or data["ref"].startswith("-"):
        raise ValueError("Invalid Git revision")
    steps = data["steps"]
    if not isinstance(steps, list) or not 1 <= len(steps) <= 20:
        raise ValueError("Use between 1 and 20 steps")
    for step in steps:
        if not isinstance(step, dict) or set(step) != {"label", "argv", "timeout_s"}:
            raise ValueError("Each step needs label, argv and timeout_s")
        if not label(step["label"], 160):
            raise ValueError("Invalid step label")
        argv = step["argv"]
        if (not isinstance(argv, list) or not 1 <= len(argv) <= 32 or
                not all(label(v, 2048) for v in argv) or argv[0].startswith("-")):
            raise ValueError("Use a nonempty executable and an array of literal arguments")
        if type(step["timeout_s"]) is not int or not 1 <= step["timeout_s"] <= 180:
            raise ValueError("Timeout must be an integer between 1 and 180 seconds")
    return data


def environment(root):
    home = root / "home"
    temp = root / "tmp"
    home.mkdir()
    temp.mkdir()
    clean = {k: os.environ[k] for k in ("PATH", "SystemRoot", "WINDIR", "PATHEXT") if k in os.environ}
    clean.update(HOME=str(home), USERPROFILE=str(home), TMP=str(temp), TEMP=str(temp), TMPDIR=str(temp),
                 PYTHONNOUSERSITE="1", GIT_TERMINAL_PROMPT="0", GIT_CONFIG_NOSYSTEM="1",
                 GIT_CONFIG_GLOBAL=os.devnull, LC_ALL="C")
    return clean


def git(repo, argv, env, **kwargs):
    return subprocess.run(["git", "--no-pager", "-C", str(repo), *argv], env=env,
                          stderr=subprocess.DEVNULL, timeout=30, check=True, **kwargs)


def safe_export(archive, destination):
    total = 0
    count = 0
    seen = set()
    with tarfile.open(archive, "r:") as source:
        for member in source:
            count += 1
            total += member.size
            name = PurePosixPath(member.name)
            windows = PureWindowsPath(member.name)
            if (count > MAX_FILES or total > MAX_BYTES or not name.parts or name.is_absolute()
                    or windows.drive or "\\" in member.name or ":" in member.name
                    or any(part in ("..", ".git") for part in name.parts)
                    or name in seen or not (member.isfile() or member.isdir())):
                raise ValueError("Snapshot exceeds limits or has an unsupported path or entry")
            seen.add(name)
            target = destination.joinpath(*name.parts)
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with source.extractfile(member) as original, target.open("xb") as copied:
                shutil.copyfileobj(original, copied)
            if member.mode & 0o100:
                target.chmod(0o755)


def replay(step, cwd, env):
    argv = step["argv"]
    started = time.monotonic()
    result = {"label": step["label"], "argv": argv}
    try:
        with subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              start_new_session=os.name == "posix") as proc:
            try:
                code = proc.wait(timeout=step["timeout_s"])
                result.update(status="passed" if code == 0 else "failed", exit_code=code)
            except subprocess.TimeoutExpired:
                if os.name == "posix":
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                else:
                    proc.kill()
                proc.wait()
                result.update(status="timeout", exit_code=None)
    except OSError as error:
        result.update(status="not-started", exit_code=None, errno=error.errno)
    result["seconds"] = round(time.monotonic() - started, 3)
    return result


def run(repo, data, execute):
    plan = validate(data)
    with tempfile.TemporaryDirectory(prefix="coldstart-") as temp:
        root = Path(temp).resolve()
        env = environment(root)
        revision = git(repo, ["rev-parse", "--verify", "--end-of-options", plan["ref"] + "^{commit}"],
                       stdout=subprocess.PIPE, text=True, env=env).stdout.strip()
        if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", revision):
            raise ValueError("Git did not return a valid commit ID")
        results = []
        report = {"commit":revision, "mode":"execute" if execute else "plan-only",
                  "host": {"system":platform.system(), "machine":platform.machine(), "python":platform.python_version()},
                  "planned_steps":plan["steps"], "results":results, "first_blocker":None}
        if not execute:
            return report
        archive = root / "source.tar"
        clean = root / "checkout"
        clean.mkdir()
        # Git archive otherwise limits the export to the current subdirectory.
        # --show-cdup gives a relative route to the root (empty for bare repos).
        to_root = git(repo, ["rev-parse", "--show-cdup"], stdout=subprocess.PIPE,
                      text=True, env=env).stdout.strip()
        with archive.open("wb") as output:
            git(repo / to_root, ["archive", "--format=tar", revision], stdout=output, env=env)
        if archive.stat().st_size > MAX_BYTES + 8 * 1024 * 1024:
            raise ValueError("Git archive exceeds the supported size")
        safe_export(archive, clean)
        for step in plan["steps"]:
            result = replay(step, clean, env)
            results.append(result)
            if result["status"] != "passed":
                report["first_blocker"] = result["label"]
                break
        return report


def write_report(report, destination):
    destination.mkdir()
    (destination / "coldstart.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8")
    steps = report["results"]
    lines = ["# ColdStart report", "", f"Commit: `{report['commit']}`", f"Mode: {report['mode']}", ""]
    if steps:
        lines += [f"{i}. {step['label']}: **{step['status']}**" +
                  (f" (exit {step['exit_code']})" if step.get("exit_code") is not None else "")
                  for i, step in enumerate(steps, 1)]
        lines += ["", f"First blocker: {report['first_blocker'] or 'None for the selected steps.'}",
                  f"Not run after blocker: {len(report['planned_steps'])-len(steps)}"]
    else:
        lines += ["No commands executed. Review the JSON plan before running."]
    lines += ["", "The run uses a clean Git export, not a fresh OS or container.", ""]
    (destination / "coldstart.md").write_text("\n".join(lines), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("plan", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("--execute", action="store_true", help="Run the trusted commands in the plan")
    args = parser.parse_args()
    try:
        if args.report.exists() or args.report.is_symlink():
            raise ValueError("Reports must use a new directory")
        with args.plan.open("rb") as stream:
            raw = stream.read(65537)
        if len(raw) > 65536:
            raise ValueError("Plan exceeds 64 KiB")
        report = run(args.repo.resolve(), json.loads(raw, object_pairs_hook=unique), args.execute)
        write_report(report, args.report)
    except (ValueError, RecursionError, OSError, subprocess.SubprocessError, tarfile.TarError) as error:
        parser.exit(2, f"ColdStart: {error}\n")
    if report["first_blocker"]:
        parser.exit(1, "Stopped at the first blocked step. See the report.\n")
    print("Approved checks passed." if args.execute else "Plan ready; no commands executed.")


if __name__ == "__main__":
    main()
