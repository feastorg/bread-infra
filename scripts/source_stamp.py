#!/usr/bin/env python3
"""Print the source stamp a board's silkscreen carries: the repo, the revision and the commit it was built from.

Usage:
    python source_stamp.py <repo-root> [--board NAME]
    python source_stamp.py --on-panel <board.kicad_pcb> <panel.kicad_pcb>    (reads $SOURCE_STAMP and its runs)

The board's silkscreen holds the KiCad text variable ${SOURCE_STAMP}. hardware/Makefile passes this script's
output to KiBot (`-E "SOURCE_STAMP=..."`), whose set_text_variables preflight fills the variable, and CI runs it
once per job, before anything touches the tree, and exports the value, so every KiBot run in the job stamps the
same thing. Example:

    github.com/feastorg/Slice_RLAY G3 r1 3049e3c

  * The repo is written with its host, from the CI's GITHUB_SERVER_URL and GITHUB_REPOSITORY, or else from the
    `origin` remote (https://, ssh:// and git@ forms).
  * The revision is the board's title-block `rev`.
  * The commit is the first 7 hex characters of HEAD, with `+dirty` when a tracked file differs from HEAD.
    KiBot writes the stamp and its two runs into the tracked .kicad_pro (text_variables), so a .kicad_pro counts
    as changed only if it differs once those are removed and the JSON is compared, not the text: KiBot rewrites
    the file in its own format. KiBot also saves the .kicad_pcb, clearing the stamp's board properties and moving
    items within the file, so a .kicad_pcb counts as changed only if its top-level items differ once those
    properties are removed, in any order. Untracked files never count, and neither does hardware/Generated/.
  * In GitHub Actions a pull request builds a merge commit that never lands on a branch, so it stamps `PR-<n>`.
    Any other build, a run by hand on another branch included, is of a commit in the repository and stamps it.
    A local build stamps the commit, with `+dirty` as above.

The stamp never contains a double quote, a dollar sign, a backtick or a backslash: hardware/Makefile and the
KiBot config quote it, and the shell reads it. A part holding one of them is an error.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from validate_board import parse_sexpr  # noqa: E402

# The stamp, and its two runs for a board too narrow for one line (OpenHPID decision 14): hardware/Makefile splits
# the stamp at its first space, so a stamp made with --board is not split where the board name ends.
VARIABLES = ("SOURCE_STAMP", "SOURCE_STAMP_PATH", "SOURCE_STAMP_REV")
UNSAFE = set('"$`\\')
SHA_LEN = 7
REV = re.compile(r'\(title_block\b.*?\(rev\s+"((?:[^"\\]|\\.)*)"\)', re.S)


def git(repo: Path, *args: str) -> str:
    # A CI container's user may not own the checkout; trust this one repo, not every directory.
    return subprocess.run(
        ["git", "-c", f"safe.directory={repo}", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def repo_path(url: str) -> str:
    """`host/owner/repo` from a remote URL: https://host/owner/repo(.git), ssh://git@host[:port]/owner/repo,
    or git@host:owner/repo."""
    url = url.strip()
    m = re.match(r"^[a-z][a-z0-9+.-]*://(?:[^@/]+@)?([^/:]+)(?::\d+)?/(.+)$", url)
    if not m:
        m = re.match(r"^(?:[^@/]+@)?([^/:]+):(.+)$", url)
    if not m:
        raise ValueError(f"cannot read a repo path from remote {url!r}")
    host, path = m.group(1), m.group(2).strip("/")
    if path.endswith(".git"):
        path = path[: -len(".git")]
    return f"{host}/{path}"


def repo_from_env(env: dict[str, str]) -> str | None:
    if not env.get("GITHUB_REPOSITORY"):
        return None
    host = re.sub(r"^https?://", "", env.get("GITHUB_SERVER_URL", "https://github.com")).rstrip("/")
    return f"{host}/{env['GITHUB_REPOSITORY']}"


def revision(hardware: Path) -> str:
    """The title-block rev of the board's .kicad_pcb."""
    pcbs = sorted(hardware.glob("*.kicad_pcb"))
    if len(pcbs) != 1:
        raise ValueError(f"expected one .kicad_pcb in {hardware}, found {len(pcbs)}")
    m = REV.search(pcbs[0].read_text())
    if not m or not m.group(1).strip():
        raise ValueError(f"{pcbs[0].name}: no title-block rev")
    return m.group(1).strip()


def without_stamp(text: str) -> object:
    data = json.loads(text)
    tv = data.get("text_variables")
    if isinstance(tv, dict):
        for name in VARIABLES:
            tv.pop(name, None)
    return data


def board_without_stamp(text: str) -> Counter:
    """A .kicad_pcb as KiBot's save leaves it the same: its top-level items in any order, without the board
    properties for the stamp variables. KiBot's set_text_variables clears those properties, which a KiCad save
    bakes into the board, and saves the board, moving items within the file (Loaf_x004, 2026-12-15)."""
    items = parse_sexpr(text)  # ["kicad_pcb", item, ...]
    if items[:1] != ["kicad_pcb"]:
        raise ValueError("not a KiCad board")
    return Counter(
        repr(item)
        for item in items[1:]
        if not (isinstance(item, list) and item[:1] == ["property"] and len(item) > 1 and item[1] in VARIABLES)
    )


def dirty(repo: Path) -> bool:
    """Does a tracked file differ from HEAD, apart from KiBot's own writes: the stamp in a .kicad_pro, and the
    stamp's board properties and the order of items in a .kicad_pcb?"""
    changed = git(repo, "diff", "--name-only", "HEAD", "--").splitlines()
    for name in changed:
        if name.startswith("hardware/Generated/"):
            continue
        same = {".kicad_pro": without_stamp, ".kicad_pcb": board_without_stamp}.get(Path(name).suffix)
        path = repo / name
        if same and path.is_file():
            try:
                if same(path.read_text()) == same(git(repo, "show", f"HEAD:{name}")):
                    continue
            except (json.JSONDecodeError, IndexError, ValueError, subprocess.CalledProcessError):
                return True
        return True
    return False


def ci_preview(env: dict[str, str]) -> str | None:
    """In GitHub Actions, the placeholder for a pull request's build, whose merge commit never lands; else None.
    Every other build (the default branch, a tag, a run by hand on another branch) is of a commit that exists in the
    repository, so it stamps that commit (OpenHPID decision 7)."""
    if env.get("GITHUB_ACTIONS") != "true":
        return None
    m = re.match(r"^refs/pull/(\d+)/", env.get("GITHUB_REF", ""))
    return f"PR-{m.group(1)}" if m else None


def stamp(repo: Path, env: dict[str, str], board: str | None = None) -> str:
    path = repo_from_env(env) or repo_path(git(repo, "remote", "get-url", "origin"))
    parts = [path]
    if board:
        parts.append(board)
    parts.append(revision(repo / "hardware"))
    preview = ci_preview(env)
    if preview:
        parts.append(preview)
    else:
        sha = git(repo, "rev-parse", "HEAD")[:SHA_LEN]
        parts.append(sha + ("+dirty" if dirty(repo) else ""))
    text = " ".join(parts)
    if UNSAFE & set(text):
        raise ValueError(f"stamp contains one of {''.join(sorted(UNSAFE))}: {text!r}")
    return text


def orderable(text: str) -> bool:
    """Does the stamp name a commit to order from? Not a preview, a +dirty tree, UNSTAMPED or an empty one."""
    return re.search(rf" [0-9a-f]{{{SHA_LEN}}}\Z", text) is not None


TEXT = re.compile(r'\((gr_text|gr_text_box)\s+"((?:[^"\\]|\\.)*)"')


def missing_on_panel(board: str, panel: str, values: dict[str, str]) -> list[str]:
    """The board's stamp texts (as written, ${SOURCE_STAMP} or a run) that are not on the panel as KiKit leaves them.
    KiKit bakes a plain text: every variable filled in, so a stamp variable becomes its value and any other variable
    matches whatever it became. It leaves a text box as written, filled when the panel is plotted. A run is part of
    the one-line stamp and the repo path may be printed elsewhere, so the whole text has to be there."""
    on_panel = TEXT.findall(panel)
    missing = []
    for kind, text in TEXT.findall(board):
        if not any(f"${{{name}}}" in text for name in VARIABLES):
            continue
        parts = re.split(r"\$\{([^}]*)\}", text)
        pattern = "".join(
            re.escape(part) if i % 2 == 0 else re.escape(values.get(part, "")) if part in VARIABLES else ".*?"
            for i, part in enumerate(parts)
        )
        baked = re.compile(pattern, re.S)
        if not any(k == kind and (baked.fullmatch(t) or (kind == "gr_text_box" and t == text)) for k, t in on_panel):
            missing.append(text)
    return missing


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("repo", type=Path, nargs="?", default=Path("."))
    ap.add_argument("--board", help="the board's name, when the repo holds more than one")
    ap.add_argument("--on-panel", nargs=2, type=Path, metavar=("BOARD", "PANEL"), help="check the stamp reached it")
    args = ap.parse_args(argv)
    if args.on_panel:
        if not os.environ.get("SOURCE_STAMP"):
            print(
                "source_stamp: SOURCE_STAMP is not set: run --on-panel from hardware/Makefile, which exports it",
                file=sys.stderr,
            )
            return 1
        board, panel = (path.read_text(errors="ignore") for path in args.on_panel)
        missing = missing_on_panel(board, panel, {name: os.environ.get(name, "") for name in VARIABLES})
        for text in missing:
            print(
                f"source_stamp: the stamp text {text!r} is not on the JLC panel: KiKit drops a text that crosses the"
                " board outline, so make room for the longest stamp (a pull request or +dirty one)",
                file=sys.stderr,
            )
        return 1 if missing else 0
    try:
        print(stamp(args.repo.resolve(), dict(os.environ), args.board))
    except (ValueError, subprocess.CalledProcessError) as e:
        print(f"source_stamp: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
