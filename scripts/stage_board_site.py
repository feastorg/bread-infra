#!/usr/bin/env python3
"""Stage a board's Pages site: its KiBot outputs, renders and case, and redirects.

The board's documentation is published on feastorg.github.io, under
/hardware/<repo>/. A board's own Pages site keeps what only its CI makes:

    kibot/<file>        the outputs config.kibot.site.yml lists, the iBoM, and the JLC order files
    renders/<image>     the board images it lists
    case/<part>.stl     the printed case, when the board builds one
    outputs.json        what is here, for the hub to read

and redirects its root, kibot/ and every page its old docs site had to the
matching page on the hub, so old links keep working.

Usage:
    stage_board_site.py --repo Slice_X --artifacts _downloads --config docs/kibot/config.kibot.site.yml
                        --docs docs [--case docs/case] --commit <sha> --out _site
"""

from __future__ import annotations

import argparse
import fnmatch
import html
import json
import re
import shutil
from datetime import UTC, datetime
from pathlib import Path

import yaml

HUB = "https://feastorg.github.io"
IBOM = ["BoM/*_iBoM.html", "BoM/*ibom.html", "*_iBoM.html", "*ibom.html"]
# The JLC order files the board template's pcb_fab makes: published whether or not the config lists them.
JLC = [
    "*_JLC_order.md",
    "*_JLC_gerbers.zip",
    "*_JLC_gerbers_NOT_FOR_ORDER.zip",
    "*_JLC_BOM.csv",
    "*_JLC_CPL.csv",
    "*_hand_assembly.csv",
    "*_JLC_panel_top.png",
    "*_JLC_panel_bottom.png",
    "*_JLC_alignment.csv",
]
# docs/ files that built the old site and have no page of their own on the hub.
NOT_PAGES = {"_config.yml", "index.md", "readme.md"}
PERMALINK = re.compile(r"^permalink:\s*['\"]?([^'\"\n]+?)['\"]?\s*$", re.M)


def find(root: Path, pattern: str) -> list[Path]:
    """Files under root matching pattern by relative path or by name, ignoring case."""
    pat = pattern.lower()
    hits = []
    for f in root.rglob("*"):
        if not f.is_file():
            continue
        rel = f.relative_to(root).as_posix().lower()
        if fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(rel, f"*/{pat}") or fnmatch.fnmatch(f.name.lower(), pat):
            hits.append(f)
    return sorted(hits, key=lambda p: (len(p.as_posix()), p.as_posix()))


def stage_outputs(artifacts: Path, patterns: list[str], out: Path) -> list[str]:
    if not any("ibom" in p.lower() for p in patterns):
        patterns = [*patterns, *IBOM]
    patterns = [*patterns, *JLC]
    (out / "kibot").mkdir(parents=True, exist_ok=True)
    staged: list[str] = []
    for pat in patterns:
        for f in find(artifacts, pat):
            if f.name.lower() not in (s.lower() for s in staged):
                shutil.copy2(f, out / "kibot" / f.name)
                staged.append(f.name)
    return staged


def stage_renders(artifacts: Path, images: list[str], out: Path) -> list[str]:
    staged = []
    for name in images:
        hits = find(artifacts, name)
        if hits:
            (out / "renders").mkdir(parents=True, exist_ok=True)
            shutil.copy2(hits[0], out / "renders" / name)
            staged.append(name)
    return staged


def stage_case(case: Path | None, out: Path) -> list[str]:
    if case is None or not (case / "case.json").is_file():
        return []
    shutil.copytree(case, out / "case", dirs_exist_ok=True)
    parts = json.loads((case / "case.json").read_text()).get("case") or []
    return [p for p in parts if (case / f"{p}.stl").is_file()]


def old_and_new(docs: Path, md: Path) -> tuple[str, str] | None:
    """The page's path on the old docs site and on the hub, both without slashes at the ends."""
    rel = md.relative_to(docs)
    if rel.parts[0] == "kibot" or (len(rel.parts) == 1 and md.name.lower() in NOT_PAGES):
        return None
    folder = rel.parent.as_posix().strip(".")
    is_folder_page = md.name.lower() == "index.md" or (
        md.name.lower() == "readme.md" and not (md.parent / "index.md").exists()
    )
    new = folder if is_folder_page else rel.with_suffix("").as_posix()
    text = md.read_text(encoding="utf-8", errors="ignore")
    head = text.split("\n---", 1)[0] if text.startswith("---\n") else ""
    m = PERMALINK.search(head)
    old = m.group(1).strip("/") if m else new
    return old, new


def redirect_page(target: str) -> str:
    t = html.escape(target, quote=True)
    return (
        '<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">\n'
        f'<title>Moved</title><link rel="canonical" href="{t}">\n'
        f'<meta http-equiv="refresh" content="0; url={t}">\n'
        f'</head><body><p>This page is now at <a href="{t}">{t}</a>.</p></body></html>\n'
    )


def write_redirect(out: Path, path: str, target: str) -> None:
    page = out / path / "index.html" if path else out / "index.html"
    if page.exists():
        return
    page.parent.mkdir(parents=True, exist_ok=True)
    page.write_text(redirect_page(target), encoding="utf-8")


def stage_redirects(docs: Path, repo: str, out: Path) -> int:
    board = f"{HUB}/hardware/{repo}/"
    write_redirect(out, "kibot", f"{board}#design-files")
    count = 0
    for md in sorted(docs.rglob("*.md")):
        pair = old_and_new(docs, md)
        if pair is None:
            continue
        old, new = pair
        write_redirect(out, old, f"{board}{new}/" if new else board)
        count += 1
    write_redirect(out, "", board)
    return count


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Stage a board's Pages site: KiBot outputs, renders, case and redirects.")
    ap.add_argument("--repo", required=True)
    ap.add_argument("--artifacts", type=Path, required=True, help="the downloaded kibot-site artifact")
    ap.add_argument("--config", type=Path, required=True, help="docs/kibot/config.kibot.site.yml")
    ap.add_argument("--docs", type=Path, required=True, help="the board's docs/ folder")
    ap.add_argument("--case", type=Path, help="the downloaded slice-case artifact, if any")
    ap.add_argument("--commit", required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)

    cfg = yaml.safe_load(args.config.read_text()) or {}
    args.out.mkdir(parents=True, exist_ok=True)
    outputs = stage_outputs(args.artifacts, list(cfg.get("artifacts") or []), args.out)
    renders = stage_renders(args.artifacts, list(cfg.get("images") or []), args.out)
    case = stage_case(args.case, args.out)
    redirects = stage_redirects(args.docs, args.repo, args.out)
    (args.out / ".nojekyll").touch()

    manifest = {
        "repo": args.repo,
        "commit": args.commit,
        "built": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "outputs": [f"kibot/{f}" for f in outputs],
        "renders": [f"renders/{r}" for r in renders],
        "case": case,
    }
    (args.out / "outputs.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Staged {len(outputs)} outputs, {len(renders)} renders, {len(case)} case parts, {redirects} redirects.")
    if not outputs:
        print("stage_board_site: no KiBot outputs matched config.kibot.site.yml")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
