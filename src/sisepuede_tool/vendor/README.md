# Vendored code

Copied unchanged from other repositories, so the app needs nothing outside
this repo. Don't edit these files here: update them from their source and
record the new commit below.

| File | Source | Commit |
|---|---|---|
| `ssp_asix.py` | [`jcsyme/sisepuede_a6`](https://github.com/jcsyme/sisepuede_a6) `sisepuede_a6/src/ssp_asix.py` (private) | `0a947ff` (2026-11-29, "updated code with minor change") |

`ssp_asix.py` is the Article 6 calculation: `services/article6_service.py`
calls its `get_credit_estimate` (credits of each pathway against the targets
in `countries/<country>/article6/`).

To update it from a clone of `sisepuede_a6`:

```bash
cd ../sisepuede_a6 && git pull
cp sisepuede_a6/src/ssp_asix.py ../sisepuede-tool-morocco/src/sisepuede_tool/vendor/ssp_asix.py
git log -1 --format='%h %cs %s'   # the new commit, for the table above
```

Then run `pytest tests/test_article6_service.py`: a change in the functions'
arguments shows there.
