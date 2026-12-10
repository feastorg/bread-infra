# Vendored: jlcfootprint

This folder is a copy of the `jlcfootprint` package from kicad-jlcpcb-tools, unmodified.

| | |
| --- | --- |
| Source | https://github.com/Bouni/kicad-jlcpcb-tools, folder `jlcfootprint/` |
| Commit | `a1231689dd354af964eb2d3ed7fe52c41c2ce52c` (2026-12-07) |
| Licence | MIT, `LICENSE` here, copied from the repository root |
| Copied | every `.py` file and `README.md`; the package's tests, recorded fixtures and `tools/` are not copied |

`README.md` is the package's own and describes the frames, the resolver and the fetch pacing. Its
references to `tests/` and `tools/` point into the source repository.

`scripts/jlc_align.py` is the only caller. It reads boards with `boardfile`, judges parts with
`resolving.resolve_record` and fetches with `easyeda_client.EasyEdaClient`, passing its own HTTP
functions so every request carries the script's own User-Agent, not the browser one `HEADERS` names.

To update: copy the package from a newer commit over this folder, keep `LICENSE` and this file,
change the commit above, and run `just test`.
