# SAD v1.3: Cloud Run amendment

`main.tex` is a reconstructed XeLaTeX source for the supplied 40-page SAD v1.2. No original `.tex` was available. Original extractable text is editable as positioned lines, using fonts embedded in the supplied PDF. Vector table rules and rare unextractable glyphs stay in `backgrounds.pdf`. This preserves the layout; it is not the missing original flowing source.

Only backend hosting/deployment, Google Cloud authentication, related diagrams and version/pagination are amended. Other decisions and functionality are retained. `hosting-changes.json` records targeted replacements; `diagrams.tex` contains editable architecture diagrams.

Compile from this directory with XeLaTeX:

```powershell
xelatex -interaction=nonstopmode -halt-on-error main.tex
xelatex -interaction=nonstopmode -halt-on-error main.tex
```

The deliverable is copied to `output/pdf/EasyAmt_SAD_v1.3_Cloud_Run.pdf`. No Downloads file is overwritten. Keep `.tex`, backgrounds and fonts together; they form the rebuildable source package. Edit `main.tex` directly. `build_source.py ORIGINAL_V1.2.pdf` regenerates the initial reconstruction with PyMuPDF and fontTools and overwrites generated source; routine compilation does not need the original PDF or Python.

The amendment uses ADC with attached `easyamt-backend` and `roles/aiplatform.user`, no Google JSON keys or external federation. Always-allocated CPU and min/max instance 1 preserve in-process background work; idle costs and restart limits are documented in `../cloud-run.md`.
