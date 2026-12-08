# Journal

## 2026-12-08: project scaffold

- **Problem**: extract title, publication date and author from DLN monographs with calibrated per-field confidence; periodicals out of scope
- **Dataset**: target ~7,300 DNLBooks monographs from Patrinum, PDFs pending NDA + API key; MARC → labels mapping defined
- **Code**: `dataset/`, `training/`, `inference/` subprojects, root `README.md`, `AGENTS.md`, `Justfile`
