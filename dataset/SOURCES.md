# Data sources

Every source we have looked at or considered, with its status and the reason. Update this file whenever a source
is investigated, adopted or dropped.

No public dataset matches Patrinum's mix as a whole, so we assemble one source per Patrinum content type
(see `patrinum/README.md`):

| Patrinum type | Count | Public stand-in |
| ------------- | ----- | --------------- |
| E-books | 3,054 | DOAB metadata extraction, plus OpenEdition Books for French |
| Theses | 226 | French-Science-Commons (PDFs from HAL) |
| Brochures | 3,863 | FinGreyLit, as a test set only |

Status: **in use** · **to investigate** · **benchmark only** · **not pursued**

| Source | Status | Language | Content | Why |
| ------ | ------ | -------- | ------- | --- |
| BCUL DLN monographs ([Patrinum DNLBooks](https://patrinum.ch/search?c=DNLBooks&cc=DNLBooks&ln=fr)) | postponed | mostly French | ~7,300 labelled monographs, ~80% born-digital | The target task. Private; postponed on 2026-12-14 because the NDA and an API key with file access will likely not arrive in time for the course; the model is trained and evaluated on the public sources. DNLBooks is a query-defined TIND collection (7,380), not an OAI set: its MARC is harvested from the TIND API (`c=DNLBooks&format=xml`); 7,370 have a PDF link. See `patrinum/README.md` |
| BCUL DLN periodicals | not pursued | French | ~1,300 periodicals | Out of scope: we target monographs only |
| [SONAR](https://sonar.ch) | in use | 95% English overall; 10,054 French | 13,516 non-articles (theses, books, reports) + 1,500 sampled articles | REST JSON with PDF links; MARC via swisscovery for some books and theses. See `sonar.ch/FIELDS.md` |
| [DOAB metadata extraction](https://huggingface.co/datasets/biglam/doab-metadata-extraction) (from [DOAB](https://www.doabooks.org)) | in use | mostly English, then German, Spanish, Italian; ~2% French | 8,086 open books with first-page images, text and full MARC records; licence per record | Stand-in for Patrinum e-books (3,054). Metadata harvested without the page images; PDFs downloaded from `url_pdf` as a sample, CC BY / BY-SA only (commercial use, no ND) and French, English, German, Italian only. See `doab/README.md` |
| [OpenEdition Books](https://books.openedition.org) | to investigate | French | open-access academic books | Adds French e-books with the same MARC format as DOAB. Must be harvested ourselves |
| [French-Science-Commons](https://huggingface.co/datasets/PleIAs/French-Science-Commons) | to investigate | French | 1.25M documents (59k theses) as page-level Markdown text, 37 GB; licence per entry | Stand-in for Patrinum theses (226). No PDFs and no layout, so only the metadata is useful: PDFs must be fetched again from HAL. Filter on licence and keep theses only |
| [FinGreyLit](https://github.com/NatLibFi/FinGreyLit) | to investigate (test set) | Finnish, Swedish, English | ~800 grey-literature documents from Finland's legal deposit; metadata CC0, PDFs linked only and copyrighted by their authors | Closest public match to the DLN and to Patrinum brochures (3,863), but only big enough as a test set. Do not redistribute the PDFs |
| [Folia](https://folia.unifr.ch) (Fribourg) | not pursued | French, German | theses, books, articles | Runs on the SONAR platform and its records appear in SONAR under the `unifr` organisation (12,519 documents), so the SONAR harvest already covers it. Verify the overlap |
| [HAL](https://hal.science) + [theses.fr](https://theses.fr) | to investigate | French | born-digital theses and books | The largest French source. Its API filters by document type and licence |
| [Serval UNIL](https://serval.unil.ch) | to investigate | mostly French | Lausanne theses and books | Close to BCUL in region and language. Harvested over OAI |
| [Archive ouverte UNIGE](https://archive-ouverte.unige.ch) | to investigate | French | Geneva theses and books | Same reasoning as Serval |
| [Infoscience EPFL](https://infoscience.epfl.ch) | to investigate (low priority) | mostly English | theses, reports | Metadata is CC0, but there is little French |
| [e-rara](https://www.e-rara.ch) | not pursued | multilingual | old scanned prints | Mostly old scans, unlike DLN born-digital PDFs. Could serve later for OCR robustness only |
| [e-periodica](https://www.e-periodica.ch) | not pursued | German, French, Italian, Romansh, English | 1,107 Swiss journals, 1.07M articles, 11.3M pages, 18th c. to today, OCR on every page | Checked 2026-12-14 as a stand-in for Patrinum's bulletins and magazines. Most content is In Copyright, and the [terms](https://www.e-periodica.ch/terms) forbid copying the collection to other servers without written consent from the rights holders and ETH. OAI-PMH (`/oai/dataprovider`) has `oai_dc` per article only: no cover or issue record, year only, author often `[s.n.]`, language empty in samples. robots.txt: crawl delay 10 s, OAI and search disallowed for crawlers. Usable only with an ETH research agreement, restricted to journals with public-domain or CC rights statements |
| [Le Temps archives](https://www.letempsarchives.ch) | not pursued | French | Journal de Genève, Gazette de Lausanne, Nouveau Quotidien, 1798-1998; issue PDFs with an ABBYY text layer (~300 MB per issue) | Checked 2026-12-14: direct PDF links answer 403, so no automated access without the archive's permission. Only three titles, so a model would memorise the mastheads; no document author; date given by the URL. On one 1991 front page our OCRmyPDF found the issue number and date but lost the ornamental G of the masthead (ABBYY read it). If used at all: a few hundred issues, train only, with permission |
| [Gallica](https://gallica.bnf.fr) | not pursued | French | old scanned books | Huge and French, but mostly old scans. Same caveat as e-rara |
| [BiblioPage](https://github.com/DCGM/biblio-dataset) | benchmark only | Czech, German | ~2,000 annotated title pages | Annotated boxes on old documents. Useful to compare, not to train on |
