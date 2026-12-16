"""Run local development checks with the current Python interpreter."""

import argparse
import os
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parent
V2_DIR = ROOT / "v2_moves"
LEGACY_TESTS = (
    "tests/test_instagram_required.py",
    "tests/test_music_license_gate.py",
)


def run_python(*args, cwd=ROOT):
    command = [sys.executable, "-B", *args]
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHON_DOTENV_DISABLED": "1"}
    subprocess.run(command, cwd=cwd, env=env, check=True)


def run_compatibility_checks():
    result = subprocess.run(
        ["ffmpeg", "-hide_banner", "-encoders"],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    encoders = {
        fields[1]
        for line in result.stdout.splitlines()
        if len(fields := line.split()) >= 3
    }
    missing = {"libx264", "aac"} - encoders
    if missing:
        raise SystemExit(f"Missing FFmpeg encoders: {', '.join(sorted(missing))}")
    print("FFmpeg encoders found: libx264, aac", flush=True)

    run_python("-c", "from art2 import face; assert face(22).getlength('V2') > 0", cwd=V2_DIR)
    for script in ("check_moves.py", "check_stories.py", "check_repetition.py", "check_openrouter.py"):
        run_python(script, cwd=V2_DIR)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("lint", "test", "check", "test-legacy"))
    command = parser.parse_args().command

    try:
        if command in {"lint", "check"}:
            run_python("-m", "ruff", "check", ".")
        if command in {"test", "check"}:
            run_python("-m", "pytest", "-q", *(f"--ignore={path}" for path in LEGACY_TESTS))
        if command == "check":
            run_compatibility_checks()
        if command == "test-legacy":
            run_python("-m", "pytest", "-q", *LEGACY_TESTS)
    except subprocess.CalledProcessError as error:
        if error.cmd[0] == "ffmpeg" and error.stderr:
            print(error.stderr, file=sys.stderr, end="")
        return error.returncode
    except FileNotFoundError as error:
        print(f"Could not start a local check: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
