# Model

LiLT + XLM-RoBERTa base (`nielsr/lilt-xlm-roberta-base`, MIT) fine-tuned for token classification: every token of a
page gets one of 7 BIO tags, and code assembles the tagged spans into title, authors and year with a confidence each.
Numbers come from [JOURNAL.md](../JOURNAL.md).

## Architecture

```
words + boxes (0-1000) ──► tokenizer (sub-tokens inherit the word box), 512-token windows, stride 128
        │
        ├── text stream: XLM-RoBERTa base, 12 layers, hidden 768
        └── layout stream: LiLT, 12 layers, hidden 192 (box embeddings only)
              ▲ bidirectional attention coupling between the two streams at every layer
        │
        ▼
text stream output, 768 per token ──► linear head 768 → 7 ──► softmax over 7 tags
(the layout stream shapes the text attention at every layer but is not part of the output)
```

| Part | Parameters |
| --- | ---: |
| Word embeddings (XLM-R vocabulary, 250,002 tokens × 768) | 192.0M |
| Other text embeddings (positions, token type, layer norm) | 0.4M |
| Text transformer (XLM-R encoder layers) | 85.1M |
| Layout stream (LiLT) | 6.1M |
| Classification head 768 → 7 (weights + bias) | 5.4k |
| **Total** | **283.6M** |

Two thirds of the weights are the multilingual vocabulary. The head is tiny, so training it alone cannot work: token
tagging needs the encoder to adapt, and fine-tuning updates every weight.

## Tags

`O`, `B-TITLE`, `I-TITLE`, `B-AUTHOR`, `I-AUTHOR`, `B-DATE`, `I-DATE`. `B-` starts a field, `I-` continues it, `O` is
any other word. On overlaps title wins over author, author over date (a year inside a title stays a title tag).

- **First sub-token rule**: a word split into several sub-tokens carries its tag on the first sub-token only; the
  others get `-100` and are ignored by the loss. Every sub-token inherits the word's box.
- Special tokens get the box `[0, 0, 0, 0]` and label `-100`.

## Input

- Pages: the first 5 and the last 3 of each PDF (`IFAGE_FIRST_PAGES=5`, `IFAGE_LAST_PAGES=3`); why, in
  [DATASET.md](DATASET.md#why-the-first-5--last-3-pages).
- Layer: the OCR PDF when OCR ran, else the original PDF. Words and boxes from PyMuPDF, boxes normalised to 0-1000.
- Each page is tokenized into windows of 512 tokens with a stride of 128. SONAR `s2` train: 137,884 windows for
  11,655 documents (11.8 per document).

## From tags to fields

Per document: the best title span, every author span with confidence ≥ 0.5 (at least one), and the best date span
that yields a year by rule (four-digit year, else a valid `dd/mm/yy`). A field's confidence is taken from the softmax.
Scoring: title correct at `fuzz.ratio` ≥ 90 on normalised text (exact match reported too), author when a predicted
name matches a labelled one in either order, year when equal. Accuracy = correct / labelled, precision = correct /
predicted. The author score ignores extra names (an edited volume answered with its chapter authors plus the editor
still counts), so a strict one is reported beside it: names are matched one to one, `exact` needs every labelled name
and no extra one, and `name_precision` / `name_recall` count matched names over predicted / labelled names.
`just training rescore` recomputes eval files from their per-document CSV, so older runs get it without the GPU.

## Training (`stage1`)

| Setting | Value |
| --- | --- |
| Data | SONAR export `s2`: train 11,655 / val 1,414 / test 1,414 documents |
| Epochs | 5, 17,236 steps per epoch, 86,180 steps |
| Batch | 8 windows, bf16 on the L4 |
| Optimiser | AdamW, learning rate 5e-5, warmup 10%, linear decay to 0, weight decay 0.01, seed 42 (defaults at commit `172c73a`) |
| Checkpoint kept | best val span F1 (`metric_for_best_model="f1"`): epoch 5 |
| Hardware | Nvidia L4 24 GB (Infomaniak, Switzerland), 2.45 steps/s |
| Duration | 37,472 s training (10 h 25 min), 37,750 s whole run |

Per epoch on `s2` val (1 / 2 / 3 / 4 / 5):

| Metric | 1 | 2 | 3 | 4 | 5 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Val loss | 0.0265 | 0.0277 | 0.0278 | 0.0328 | 0.0360 |
| Span F1 | 0.727 | 0.746 | 0.771 | 0.779 | 0.787 |
| Train loss (end of epoch, mean over 1k steps) | ~0.023 | ~0.016 | ~0.011 | | |

Val loss rises after epoch 1 while span F1 keeps rising: the model becomes overconfident on its errors. Document-level
year accuracy on val fell from 0.833 (epoch 1, `stage1-e1`) to 0.787 (epoch 5) while date span F1 rose from 0.738 to
0.824, because copied years in the labels reward tagging every year. Later runs stop at 3 epochs at most.

## Results (`stage1`, epoch 5, document level)

| Split | Title acc. (exact) | Title prec. | Author acc. | Author prec. | Year acc. | Year prec. |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| SONAR `s2` val (1,414) | 0.852 (0.747) | 0.887 | 0.903 | 0.918 | 0.787 | 0.854 |
| SONAR `s2` test (1,414) | 0.886 (0.803) | 0.913 | 0.907 | 0.935 | 0.807 | 0.894 |
| `stage1-e1` (epoch 1), val | 0.838 (0.741) | | 0.881 | | 0.833 | |

## Inference speed

`stage1-e1`, no quantisation, 512-token windows:

| Runtime | Windows/s | Seconds per document |
| --- | ---: | ---: |
| PyTorch fp32, Core i7-1360P, 12 threads, batch 16 (100 test documents) | 1.2 | 13.5 (median 12.4, p95 26.6) |
| PyTorch fp32, 4 threads (20 test documents) | 1.19 | 10.5 |
| OpenVINO CPU (same 20) | 1.79 | 7.0 |
| OpenVINO laptop iGPU, half precision (same 20) | 7.14 | 1.75 (~2,000 documents per hour) |

Training on the L4: 2.45 steps/s × 8 windows ≈ 20 windows/s with backpropagation. A one-page born-digital PDF takes
0.6-1.0 s in the model; OCR of a one-page scan adds about 5 s.
