# Data sources

Every source we have looked at or considered, with its status and the reason. Update this file whenever a source
is investigated, adopted or dropped.

Status: **in use** · **to investigate** · **benchmark only** · **not pursued**

| Source | Status | Language | Content | Why |
| ------ | ------ | -------- | ------- | --- |
| BCUL DLN monographs ([Patrinum DNLBooks](https://patrinum.ch/search?c=DNLBooks&cc=DNLBooks&ln=fr)) | in use | mostly French | ~7,300 labelled monographs, ~80% born-digital | The target task. Private; PDFs pending NDA + API key. DNLBooks is a query-defined TIND collection (7,371), not an OAI set: metadata comes from OAI set `Notices_bibliographiques` (14,810) filtered on 983 $b, 972 $a, 037 $a and 856 4_ $u. See `patrinum/README.md` |
| BCUL DLN periodicals | not pursued | French | ~1,300 periodicals | Out of scope: we target monographs only |
| [SONAR](https://sonar.ch) | in use | 95% English overall; 10,054 French | 13,516 non-articles (theses, books, reports) + 1,500 sampled articles | REST JSON with PDF links; MARC via swisscovery for some books and theses. See `sonar.ch/FIELDS.md` |
| [Folia](https://folia.unifr.ch) (Fribourg) | not pursued | French, German | theses, books, articles | Runs on the SONAR platform and its records appear in SONAR under the `unifr` organisation (12,519 documents), so the SONAR harvest already covers it. Verify the overlap |
| [HAL](https://hal.science) + [theses.fr](https://theses.fr) | to investigate | French | born-digital theses and books | The largest French source. Its API filters by document type and licence |
| [Serval UNIL](https://serval.unil.ch) | to investigate | mostly French | Lausanne theses and books | Close to BCUL in region and language. Harvested over OAI |
| [Archive ouverte UNIGE](https://archive-ouverte.unige.ch) | to investigate | French | Geneva theses and books | Same reasoning as Serval |
| [Infoscience EPFL](https://infoscience.epfl.ch) | to investigate (low priority) | mostly English | theses, reports | Metadata is CC0, but there is little French |
| [e-rara](https://www.e-rara.ch) | not pursued | multilingual | old scanned prints | Mostly old scans, unlike DLN born-digital PDFs. Could serve later for OCR robustness only |
| [e-periodica](https://www.e-periodica.ch) | not pursued | multilingual | scanned periodicals | Periodicals and old scans. Could serve later for OCR robustness only |
| [Gallica](https://gallica.bnf.fr) | not pursued | French | old scanned books | Huge and French, but mostly old scans. Same caveat as e-rara |
| [BiblioPage](https://github.com/DCGM/biblio-dataset) | benchmark only | Czech, German | ~2,000 annotated title pages | Annotated boxes on old documents. Useful to compare, not to train on |
