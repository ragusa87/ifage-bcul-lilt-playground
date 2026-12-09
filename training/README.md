# training

Trains and evaluates models on the outputs of `dataset/`.

## Model choice

Inputs are words with boxes from French (plus German and Italian) PDFs, no page images.

| Model        | Inputs                | Languages              | Licence     | Fit                                                        |
| ------------ | --------------------- | ---------------------- | ----------- | ---------------------------------------------------------- |
| LiLT + XLM-R | text + boxes          | multilingual           | MIT         | Primary: layout-aware, no images needed                    |
| LayoutXLM    | text + boxes + image  | multilingual           | CC BY-NC-SA | Strong, but needs page images and is non-commercial        |
| LayoutLMv3   | text + boxes + image  | English only           | CC BY-NC-SA | Not a fit for French                                       |
| XLM-R        | text only             | multilingual           | MIT         | Fallback and baseline without layout                       |
| CamemBERT    | text only             | French only            | MIT         | Text-only French baseline                                  |
