# portal

`just serve` starts one site on http://127.0.0.1:8000 with the same header and theme on every page
(`ifage_common.ui`, light and dark). It only assembles the other subprojects; nothing imports it.

| Path | Shows | From |
| --- | --- | --- |
| `/` | one card per section, documents per source, runs with weights | `server.py` |
| `/data/` | pipeline, `/data/labels`, `/data/sources/<name>` with the PDFs | `dataset/dashboard`, mounted through `a2wsgi` |
| `/slides` | the jury deck in a frame; `/slides/deck/` opens it alone. The frame URL carries the deck file date and the files are sent with `no-cache`, so a refresh shows the latest edit. The URL hash follows the current slide, so a refresh stays on it | `slides/` |
| `/results` | finished runs under `$IFAGE_DATA_DIR/weights`: changes vs `configs/baseline.toml`, val / test / outside accuracy per field, train time, `curves.png`, regex baseline; a compare card overlays the runs (val span F1 per epoch for all fields or one, document accuracy per field on val or test) with a checkbox per run, smoke runs unchecked | `training/tools.py`, chart data from `comparison.py`, drawn by `static/compare.js` |
| `/model/` | upload a PDF, or click a document of an export split (val by default) to compare the prediction with its expected labels, with a run picked from those with weights; API at `/model/predict`, `/model/samples`, `/model/runs`, `/model/docs` | `inference/service.py`, split documents from `samples.py`, model cards from `runcards.py` |

`just serve [--port 8000 --host 0.0.0.0 --run stage1-e1 --threads 4]`. No model is loaded at start: the first upload
for a run loads it (a few seconds) and only the last loaded run stays in memory. Without `$IFAGE_DATA_DIR`, PDF
links and the model show as unavailable, results come from the committed `training/results/` snapshot
(`just training results-snapshot`), and the rest works. The label page is fast only once
`just dashboard cache` has stored its stats (see `dataset/dashboard/README.md`).

`dataset/dashboard` and `dataset/export` both have a `sources.py`, so `server.py` puts the dashboard first on
`sys.path` and imports it before `inference/predict.py`; a test checks it. Tests: `just portal test`.
