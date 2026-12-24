# bread-infra

BREADS definitions, specifications, schemas, templates, and reusable CI
infrastructure for BREADS-compatible hardware repos.

- **`spec/`** — Human-readable specifications and BREADS terminology
- **`rfcs/`** — Proposed changes to the standards, reviewed before they land in `spec/`
- **`schemas/`** — JSON Schemas for manifest validation (machine-readable)
- **`templates/`** — Copy-paste manifest templates for new repos
- **`.github/workflows/`** — Reusable CI workflows (KiBot, docs deployment, manifest validation)
- **`scripts/`** — Build and validation helper scripts
- **`data/`** — Tables the scripts read: `jlc-placement.csv`, JLC's rotation and origin per part, and `pin-sizes.csv`, the pins of parts with leads ([`docs/jlc-ordering.md`](docs/jlc-ordering.md))
- **`vendor/`** — Third-party code kept as delivered, each with its licence and source

Start with [`spec/terminology.md`](spec/terminology.md) for the active
definitions of BREAD, BREADS, Slices, Loaves, and Grains.

[`spec/slice/slice-interface-1.md`](spec/slice/slice-interface-1.md) is the
10-pin bus every Slice and Loaf uses today: the pin map, signals, and where
the bus and mounting holes sit on a board.

For Slice firmware, [`spec/slice/firmware.md`](spec/slice/firmware.md) defines
what every Slice's firmware does the same way, and
[`spec/firmware-layering.md`](spec/firmware-layering.md) sets out where shared
firmware code lives and what may depend on what.

BREAD started as an open-source hardware project on OSF. See
[`CITATION.md`](CITATION.md) for how to cite it, the papers and thesis behind
it, and which OSF page each Slice came from.

See [Slice_TEMP_NANO_S2L](https://github.com/feastorg/Slice_TEMP_NANO_S2L) for an example of the required auxiliary and template files.

Results of testing a Slice on real hardware go in that Slice's `docs/bench/`:
see [`spec/slice/bench-records.md`](spec/slice/bench-records.md) and
[`templates/bench-record.md`](templates/bench-record.md).

## Usage

This repo contains reusable workflows, specifications, and scripts for
BREADS-compatible hardware repos.
It is not meant to be triggered directly.

To use in other repos, copy [`templates/docs-pipeline.yml`](templates/docs-pipeline.yml)
to `.github/workflows/docs-pipeline.yml`. It wires up manifest and board validation,
KiBot ERC/DRC, the case build and the board's Pages site, and it runs on **every pull
request** as well as pushes — hardware checks that only run after merge cannot stop
anything from breaking. Its final `ok` job passes only when the others did; it is the
one check branch protection requires of a board.

A board's documentation, its `docs/` folder, is published on
[feastorg.github.io](https://feastorg.github.io/hardware/), under `/hardware/<repo>/`.
`deploy-pages.yml` gives the board's own Pages site what only its CI makes, staged by
[`scripts/stage_board_site.py`](scripts/stage_board_site.py):

| Path | What |
| --- | --- |
| `kibot/<file>` | the outputs `docs/kibot/config.kibot.site.yml` lists under `artifacts`, the iBoM, and the JLC order files |
| `renders/<image>` | the board images it lists under `images` |
| `case/<part>.stl` | the printed case, when the board builds one |
| `outputs.json` | what the site holds, for feastorg.github.io to read |

Its root, `kibot/` and every page the board's old docs site had redirect to the matching
page on feastorg.github.io. Nothing is committed back to the board's `main`.

Board repos also need [`templates/hardware.Makefile`](templates/hardware.Makefile) at
`hardware/Makefile`, and [`templates/gitignore`](templates/gitignore) at `.gitignore`.
A Slice's `README.md` starts from [`templates/slice-README.md`](templates/slice-README.md).
A Slice takes [`templates/BREAD_Slice.kicad_dru`](templates/BREAD_Slice.kicad_dru) at
`hardware/BREAD_Slice.kicad_dru`, so DRC passes over the bus socket's silk at the bus edge;
a board with its own rules file adds the rule to it.

### Releasing a board

Copy [`templates/release.yml`](templates/release.yml) to `.github/workflows/release.yml`.
Pushing a tag such as `g3-r1` then publishes main's build of that commit as a GitHub
pre-release: one zip with the order sheet, the files to upload to JLC, the schematic and
the renders. Nothing is rebuilt. The steps, from the order to the full release, are in
[Ordering a board from JLC](docs/jlc-ordering.md#releasing-a-board).

### Migrating a board to KiCad 10

```sh
scripts/upgrade_kicad10.sh <repo>          # flatpak KiCad by default
KICAD_CLI=kicad-cli scripts/upgrade_kicad10.sh <repo>   # native install
```

Uses KiCad's own `kicad-cli sch upgrade` / `pcb upgrade`. Lossless and idempotent —
safe to re-run, including on boards already migrated.

**`sch upgrade` does not cascade into hierarchical sub-sheets.** Upgrading only the
root sheet leaves every sub-sheet on the old format, which looks migrated and is not.
This script upgrades every sheet it finds.

It only migrates the file format. It does **not** fix broken library references,
re-link footprints from the schematic, or fix annotation errors — run
`validate_board.py` afterwards to see what is still wrong.

### Board validation

[`validate-board.yml`](.github/workflows/validate-board.yml) checks that a board is
actually aligned with BREADS, not merely that it opens in KiCad:

| Check | Why |
| --- | --- |
| KiCad 10 file format | A board saved by KiCad 9 opens fine; the version stamp is the only signal. |
| `footprint_symbol_mismatch` severity is `error` | KiCad's **default is `warning`**, and KiBot's DRC preflight only fails on errors — so `schematic_parity: true` runs the check and can never fail it. |
| Every library reference resolves | KiCad embeds footprint geometry in the `.kicad_pcb`, so a board renders and fabricates long after its library reference has rotted. |
| `hardware/Makefile` targets not swapped | KiBot's `-s` **skips** the named preflight, so `drc: kibot -s drc` skips DRC. |
| `.gitignore` ignores `.history/` | KiCad 10's Local History `git_repository_init()`s `<project>/.history`. It is a **nested git repo**; the `.gitignore` KiCad writes *inside* it governs KiCad's history repo, not yours. Committing it adds a broken gitlink. |
| The board meets its format | A board drifts from its template one moved part at a time. Checked against [`spec/slice/formats.yaml`](spec/slice/formats.md); report only unless `--format enforce`. |
| Pre-fab: every fitted part has an `MPN`, every SMD part an `LCSC` | JLC places only parts with an LCSC number, and the rest are bought from the hand-assembly list. One advisory line unless `--prefab`, which lists each part and fails. See [Ordering a board from JLC](docs/jlc-ordering.md). |
| Pre-fab: the copper ring of every plated part hole | KiCad's DRC checks a ring only against the board's own rule, not JLC's minimum. Fails with `--prefab`. See [Copper ring of a part's hole](docs/jlc-ordering.md#copper-ring-of-a-parts-hole). |
| Pre-fab: every pin goes into its hole | JLC may make a hole 0.08 mm smaller than drawn. Pin sizes are in `data/pin-sizes.csv`; one from a maker's sheet fails with `--prefab`. See [Pins and their holes](docs/jlc-ordering.md#pins-and-their-holes). |

Run it locally:

```sh
python3 scripts/validate_board.py <repo> --master-lib <KiCad-Master-Lib>
```

A green **Validate Board** is the definition of "this board is done".

### Building a Slice's case

[`build-case.yml`](.github/workflows/build-case.yml) builds a Slice's 3D-printed case
in the Slice's own CI. It runs the format check on the board, then
[bread-mechanical](https://github.com/feastorg/bread-mechanical)'s case library,
pinned at a release tag (`CASE_LIBRARY_REF`), and uploads the tray, lid, front
panel and USB plug as STLs, with `case.json` (the inputs it used), in the `slice-case`
artifact. A board the case does not fit fails the job with each reason: a format
finding the case is built around, an exception it has no response to yet, or a format
it has not checked.

A board adopts it in its `docs-pipeline.yml`. It adds the job, and `deploy-pages` waits
for it and takes the parts, so they are on the board's site under `case/`. Take both
workflows from the same release: an older `deploy-pages` has no `with_case` input, and
the whole pipeline then fails to start.

```yaml
  build-case:
    uses: feastorg/bread-infra/.github/workflows/build-case.yml@vX.Y.Z

  deploy-pages:
    uses: feastorg/bread-infra/.github/workflows/deploy-pages.yml@vX.Y.Z
    needs: [kibot, build-case]
    with:
      # ...as before, plus:
      with_case: true
```

A board whose case fails then fails its pipeline, and its site is not deployed until the
board is fixed or the deviation declared.

Run the same steps locally:

```sh
python3 scripts/case_findings.py <repo> --out findings.json
uv run --project <bread-mechanical> python -m bread_case build \
  --formats spec/slice/formats.yaml --slice-yaml <repo>/slice.yaml \
  --findings findings.json --out <empty dir>
```

## Development

The scripts' dependencies are declared in `pyproject.toml` and locked in
`uv.lock`. With [uv](https://docs.astral.sh/uv/) and
[just](https://just.systems/):

```sh
just setup   # install the locked dependencies into .venv
just check   # format check, lint, type check
just test    # unit tests in tests/
```

`.github/workflows/ci.yml` runs the same three on every pull request here.

## Releasing

Boards call the reusable workflows at a tag, `@vX.Y.Z`. Those workflows check
bread-infra out a second time for the scripts they run, at `inputs.infra_ref`.
On main its default is `main`; a release tag's commit sets it to the tag, so a
board pinned at a tag runs that tag's scripts:

```sh
git switch --detach origin/main
python3 scripts/set_infra_ref.py vX.Y.Z
git commit -am "chore(release): vX.Y.Z"
git tag -a vX.Y.Z -m "vX.Y.Z"
git push origin vX.Y.Z
```

The release commit is reachable only from its tag, so main keeps `main`. CI on
the tag push runs `set_infra_ref.py --check vX.Y.Z` and fails if the defaults
do not name the tag. Add the release's CHANGELOG section on main first.

Once the tag is pushed, point `templates/docs-pipeline.yml`
and `templates/release.yml` at it on main, so a new board starts on the release.
