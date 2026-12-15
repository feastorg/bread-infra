#!/usr/bin/env python3
"""Find and package the build a board's release publishes. board-release.yml runs it on a tag such as `g3-r1`.

Usage:
    board_release.py find <board repo> --branch main [--tag g3-r1]
    board_release.py package <board repo> --build <kibot-site> --out <folder>    (reads $SOURCE_STAMP)

`find` computes the checkout's source stamp and checks that its revision is the tag (`G3 r1` is `g3-r1`; a Grain,
whose repo has a grain.yaml, has no generation, and its `r1` is `r1`), that the commit is on the default branch
and that the tag has no release yet. Then it finds the default branch's Docs Pipeline run that built this commit. It
never asks for a new build: KiCad-Master-Lib moves, so a rebuild can differ from the one main made. Without --tag, a
dry run, the tag is the one the revision names.

`package` checks that build's order sheet against the stamp and writes <board>-<tag>-jlc.zip: what it takes to order
the board, with SHA256SUMS. The same build always gives the same bytes.

Both print `name=value` lines for $GITHUB_OUTPUT. See docs/jlc-ordering.md, "Releasing a board".
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import jlc_order  # noqa: E402
import source_stamp  # noqa: E402

# A Slice's or a Loaf's revision, and a Grain's, which has no generation (spec/grain/grain-manifest-spec.md).
REVISION = {False: ("G[0-9]+ r[0-9]+", "G3 r1"), True: ("r[0-9]+", "r1")}


def is_grain(checkout: Path) -> bool:
    grain = (checkout / "grain.yaml").is_file()
    for other in ("slice.yaml", "loaf.yaml"):
        if grain and (checkout / other).is_file():
            raise ValueError(f"the repo has both {other} and grain.yaml, so its revision form is unknown: keep one")
    return grain


def read_stamp(stamp: str, grain: bool) -> tuple[str, str, str, str]:
    """The board, revision, tag and short commit a stamp names."""
    revision, example = REVISION[grain]
    m = re.fullmatch(rf"\S+/([\w.-]+) ({revision}) ([0-9a-f]{{7}})", stamp)
    if not m:
        raise ValueError(f"source stamp {stamp!r} does not name a revision like `{example}` and a commit")
    board, revision, commit = m.groups()
    return board, revision, revision.lower().replace(" ", "-"), commit


def api(path: str):
    return json.loads(subprocess.run(["gh", "api", path], check=True, capture_output=True, text=True).stdout)


def find_run(repo: str, sha: str, branch: str) -> int:
    """The newest successful Docs Pipeline run of the default branch that built this commit and still has its files.

    The event matters: a pull request from a fork's branch called main also has head_branch main."""
    runs = api(f"repos/{repo}/actions/workflows/docs-pipeline.yml/runs?head_sha={sha}&per_page=100")["workflow_runs"]
    for run in sorted(runs, key=lambda r: r["id"], reverse=True):
        if (
            run["head_sha"] == sha
            and run["head_branch"] == branch
            and run["event"] in ("push", "workflow_dispatch")
            and run["conclusion"] == "success"
        ):
            artifacts = api(f"repos/{repo}/actions/runs/{run['id']}/artifacts?name=kibot-site")["artifacts"]
            if any(not a["expired"] for a in artifacts):
                return run["id"]
    raise ValueError(
        f"no successful Docs Pipeline run on {branch} has the files for {sha}, or they expired: "
        f"run Docs Pipeline on {branch}, which builds its newest commit, then run this again"
    )


def find(checkout: Path, branch: str, tag: str) -> dict[str, object]:
    stamp = source_stamp.stamp(checkout, dict(os.environ))
    board, revision, want, _ = read_stamp(stamp, is_grain(checkout))
    if tag and tag != want:
        raise ValueError(f"tag {tag!r} is not the board's revision, {revision}: expected {want}")
    sha = source_stamp.git(checkout, "rev-parse", "HEAD")
    if source_stamp.git(checkout, "merge-base", sha, f"origin/{branch}") != sha:
        raise ValueError(f"{sha} is not on {branch}")
    repo = os.environ["GITHUB_REPOSITORY"]
    if tag and any(r["tag_name"] == tag for r in api(f"repos/{repo}/releases?per_page=100")):
        raise ValueError(f"{tag} is already released; a change is a new revision")
    return {"stamp": stamp, "title": f"{board} {revision}", "run_id": find_run(repo, sha, branch)}


def package(checkout: Path, build: Path, out: Path, stamp: str) -> dict[str, object]:
    board, _, tag, commit = read_stamp(stamp, is_grain(checkout))
    sheet = build / "JLC" / f"{board}_JLC_order.md"
    if not sheet.is_file():
        raise ValueError(f"the build has no {sheet.name}: its Docs Pipeline run made no order files (pcb_fab)")
    if blocked := sorted(p.name for p in build.rglob("*NOT_FOR_ORDER*")):
        raise ValueError(f"the build is not for order: {', '.join(blocked)}")
    lines = sheet.read_text(encoding="utf-8").splitlines()
    if lines[:1] != ["Ready to order"]:
        raise ValueError(f"{sheet.name} does not start with `Ready to order`")
    for label, value in (("Commit", commit), ("Stamp on the silkscreen", stamp)):
        found = [line for line in lines if line.startswith(f"- {label}:")]
        if found != [f"- {label}: {value}"]:
            raise ValueError(f"{sheet.name}: expected `- {label}: {value}`, found {found}")

    iboms = sorted(build.glob("BoM/*-ibom.html"))
    if len(iboms) != 1:
        raise ValueError(f"expected one BoM/*-ibom.html in the build, found {len(iboms)}")
    names = ["JLC_gerbers.zip", "hand_assembly.csv"]
    # A bare board is ordered as the board itself (jlc_order.py): JLC places nothing, and there is no panel.
    if "- {}: {}".format(*jlc_order.SINGLE_PCB) not in lines:
        names += ["JLC_BOM.csv", "JLC_CPL.csv", "JLC_alignment.csv", "JLC_panel_top.png", "JLC_panel_bottom.png"]
    files = [sheet, *(build / "JLC" / f"{board}_{name}" for name in names)]
    files += [build / "Schematic.pdf", build / "PCB.pdf", iboms[0]]
    files += [build / "Images" / "board_top.png", build / "Images" / "board_bottom.png", checkout / "LICENSE"]
    # A missing file stops here, before anything is written.
    contents = {f.name: f.read_bytes() for f in files}
    sums = "".join(f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in contents.items())
    contents["SHA256SUMS"] = sums.encode()
    out.mkdir(parents=True, exist_ok=True)
    asset = out / f"{board}-{tag}-jlc.zip"
    with zipfile.ZipFile(asset, "w") as z:
        for name, data in contents.items():
            # A ZipInfo made by name is dated 1980-01-01 and stored uncompressed, so no clock and no zlib version
            # reaches the bytes. Its mode would be 000.
            info = zipfile.ZipInfo(name)
            info.external_attr = 0o644 << 16
            z.writestr(info, data)
    return {"asset": asset, "sheet": sheet}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("find", help="check the tag and find main's build of the commit")
    p.add_argument("repo", type=Path)
    p.add_argument("--branch", required=True, help="the default branch")
    p.add_argument("--tag", default="", help="the pushed tag; empty for a dry run")
    p = sub.add_parser("package", help="check the build and write the zip")
    p.add_argument("repo", type=Path)
    p.add_argument("--build", type=Path, required=True, help="the downloaded kibot-site artifact")
    p.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    try:
        if args.command == "find":
            outputs = find(args.repo.resolve(), args.branch, args.tag)
        else:
            outputs = package(args.repo, args.build, args.out, os.environ.get("SOURCE_STAMP", ""))
    except subprocess.CalledProcessError as e:
        print(f"board_release: {e}\n{e.stderr}", file=sys.stderr)
        return 1
    except (OSError, ValueError, KeyError) as e:
        print(f"board_release: {e}", file=sys.stderr)
        return 1
    for name, value in outputs.items():
        print(f"{name}={value}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
