"""Reconstruct editable positioned LaTeX from the supplied SAD v1.2 (PyMuPDF).

Run with the original PDF path. Then compile main.tex with XeLaTeX. All extracted
text becomes editable LaTeX; original vector rules stay in backgrounds.pdf.
"""
import argparse
import json
import re
from pathlib import Path
import pymupdf

ROOT = Path(__file__).resolve().parent
EDITS = {}


def edit(page, rect, text, size=10.5, leading=None, font="sans"):
    EDITS.setdefault(page, []).append(dict(rect=rect, text=text, size=size,
                                         leading=leading or size * 1.35, font=font))


# Hosting, Google identity, affected diagrams and document metadata only.
edit(1, (46,115,548,151), "Version 1.3 · 7 November 2026 · Status: Phase 1 complete, ready for scaffolding · Team of 3 ·\nHackathon MVP (16 h) · English edition (German and Spanish editions follow)",11,18)
edit(2, (90,399,366,433), "Vercel Hobby frontend; Cloud Run backend\n(europe-west3); non-commercial demo",10.5,16.5)
edit(2, (90,643,366,663), "Supabase EU; Cloud Run in europe-west3")
edit(4, (54,725,291,760), "Hosting cost vs. reliability")
edit(4, (298,725,538,760), "Always-on CPU, min instance 1; watchdog;\nidle costs documented in the README",10.5,16)
edit(7, (46,51,545,88), "ADR-010 — Privacy by design. Decision: Gemini only through a billed project; EU regions\nfor Supabase, Cloud Run in europe-west3; PDFs never stored (backend keeps bytes in",11,18)
edit(7, (46,396,548,505), "ADR-013 — Hosting. Vercel Hobby serves the static SPA (SPA rewrite unchanged). FastAPI runs from the Dockerfile on Cloud Run in europe-west3, with one uvicorn worker and the easyamt-backend service account. ADC supplies Vertex AI credentials without JSON keys or external federation. To preserve ADR-006 background work, use instance-based CPU allocation, min instances 1 and max instances 1. No keep-alive pinger is needed. Idle charges apply; restarts can still interrupt jobs. Vercel Hobby remains non-commercial.",11,17)
edit(8, (46,115,553,227), "")
edit(8, (46,272,553,633), "")
edit(9, (157,232,333,283), "Cloud Run (Docker)\neurope-west3",10.5,16)
edit(9, (343,232,539,283), "One worker/instance, CPU always on;\nADC + easyamt-backend;\nsecrets in Secret Manager",10,15)
edit(9, (157,333,333,369), "Gemini through Vertex AI\nBilled Google Cloud project",10.5,16)
edit(9, (343,333,539,369), "Cloud Billing alerts and Vertex\nquotas; application spending caps",10.5,16)
edit(9, (343,376,539,426), "Lint, type check, tests, coverage;\nVercel frontend integration;\nreviewed container release to Cloud Run",10,15)
edit(27, (231,199,538,284), "Secrets in Secret Manager, Vercel and GitHub; .env ignored by git; service-role key backend only; VITE_ values public only (API URL, Supabase URL, anon key); GitHub secret scanning on. Google access uses ADC with attached identity, no stored private key.",10.5,15.6)
edit(28, (186,356,264,375), "Cloud Logging")
edit(28, (46,650,548,669), "Google Cloud, Supabase and Vercel (art. 28). (4) Review of international",11,18)
edit(29, (54,439,237,470), "GOOGLE_CLOUD_PROJECT,\nGOOGLE_CLOUD_LOCATION",8.6,13)
edit(29, (251,439,365,470), "Vertex project and\nverified EU location",9.5,13)
edit(29, (373,439,539,470), "YOUR_PROJECT_ID, europe-west3",8.6,13)
edit(29, (373,477,539,494), "YOUR_VERIFIED_MODEL_ID",9.5)
edit(30, (46,530,548,585), "Deployment: after CI, publish a pinned image digest to Artifact Registry and release it to Cloud Run in europe-west3 with the attached easyamt-backend identity. Vercel deploys the frontend from main. Keep the CORS allowlist; add preview origins deliberately.",11,17)
edit(30, (46,600,548,622), "12.4 Environments and runtime allocation",12.5,17,"bold")
edit(30, (46,627,548,704), "One Supabase project and one Vertex project serve development and the demo. Local ADC uses developer OAuth; production ADC uses the attached service account. Use CPU always allocated, min instances 1 and max instances 1 for in-process work after 202. No external pinger is needed. Idle charges apply; verify budgets, quotas and startup probes before the demo.",11,17)
edit(32, (140,562,392,581), "deployments, service identity, privacy notice",10.2,16)
edit(32, (101,710,392,729), "applied, Cloud Run and Vercel projects, billing and",10.5,16)
edit(33, (101,312,392,332), "CORS, runtime identity, readyz",10.5,16)
edit(34, (90,82,316,117), "Cloud Run cold start or revision replacement\nduring the demo",10.3,15)
edit(34, (330,82,538,117), "Min instance 1; manual warm-up;\nwatchdog and fallback screenshots",10.3,15)
edit(35, (305,268,538,303), "Health Check API pattern; Cloud Run\nstartup/liveness and operational checks",10.5,15)
edit(36, (54,540,544,555), "   - Vercel frontend + Cloud Run backend; ADC + attached service account",9.8,15,"mono")
edit(36, (54,602,544,618), "   - Cloud Run idle cost / restarts; PyMuPDF AGPL licence",9.8,15,"mono")
edit(36, (54,633,544,650), "   - Shared Supabase and Vertex projects for dev and demo",9.8,15,"mono")
edit(37, (54,66,548,146), "   - To verify at scaffold time: exact library/image versions, Gemini SDK\n     call signature and model status, Supabase JWT verification method,\n     Cloud Run identity, CPU allocation, quotas and Vercel plan limits",10.3,16,"mono")
edit(38, (59,64,538,96), "Appendix A — Cloud Run and keyless Vertex AI",17,22,"bold")
edit(38, (59,99,538,141), "Version 1.3 · 7 November 2026 · Status: accepted. This hosting and Google authentication amendment replaces the v1.2 deployment/credential instructions. Unrelated architectural decisions and functionality remain unchanged.",10.5,13)
edit(38, (59,173,538,267), "Gemini remains accessed through Vertex AI in the billed Google Cloud project. FastAPI moves to Cloud Run in europe-west3 because organization policy restricts service-account JSON keys and the current external-host plan cannot provide the required keyless federation. Cloud Run uses ADC with the attached easyamt-backend service account (roles/aiplatform.user). No private key or external federation is needed. The LLMProvider boundary, Supabase, Vercel frontend and processing pipeline remain unchanged. Verify model/location availability and credit eligibility separately.",10.5,13.4)
edit(38, (119,322,228,366), "Earlier external\nbackend hosting\nand credentials",10,13)
edit(38, (235,322,538,366), "Vercel Hobby frontend; Cloud Run backend in europe-west3. Instance-based CPU allocation and min instance 1 have idle costs.",10,13)
edit(38, (235,549,538,604), "Vertex AI. Credential path: Cloud Run service → ADC → attached easyamt-backend identity / metadata service → short-lived Google access token → Vertex AI. No external token exchange or private key file.",10,13)
edit(38, (119,655,228,686), "Stored backend\nGoogle credentials",10,13)
edit(38, (235,655,538,712), "No Google private key is stored. ADC uses the attached runtime account. Supabase secrets are held in Secret Manager; local ADC uses developer OAuth. Logs contain no credentials or document content.",10,13)
edit(39, (235,60,538,154), "Use GOOGLE_CLOUD_PROJECT, GOOGLE_CLOUD_LOCATION, GOOGLE_GENAI_USE_VERTEXAI=true and GEMINI_MODEL. Do not define GOOGLE_APPLICATION_CREDENTIALS, GEMINI_API_KEY or GOOGLE_API_KEY on Cloud Run. Attach the service account at deployment; no external identity-provider environment variables are required.",10,13)
edit(39, (235,159,538,214), "Keep .env and all Google private/OAuth credential files out of the build context. No runtime Google credential file is mounted. Use a non-root process listening on 0.0.0.0:$PORT; configure Cloud Run health probes.",10,13)
edit(39, (235,278,538,322), "Verify Vertex model/location and credit eligibility; the attached account's IAM role; ADC without a file; CPU allocation and the single-instance configuration.",10,13)
edit(39, (59,335,538,375), "A.3 ADR-017 — ADC with an attached Cloud Run service account [ACA]",13.5,17,"bold")
edit(39, (59,376,538,642), "Context. The backend needs Vertex AI access. Organization policy restricts creating service-account JSON keys, and the previous external-host plan does not offer the required keyless federation.\n\nDecision. Run FastAPI on Cloud Run in europe-west3. Attach easyamt-backend@PROJECT_ID.iam.gserviceaccount.com as the runtime identity and grant it roles/aiplatform.user in the Vertex project. ADC obtains short-lived credentials from the metadata service; libraries refresh them. Do not set GOOGLE_APPLICATION_CREDENTIALS or use JSON/API keys. Local development continues with developer OAuth ADC.\n\nRationale. The managed runtime identity removes the external federation and stored-key dependency without changing domain/application code or the LLMProvider port. Deployer permissions are separate from runtime permissions.\n\nConsequences. Configure identity and IAM at deployment, verify model availability in the chosen EU location, and keep billing controls. Preserve in-process background tasks with always-allocated CPU, min instance 1 and max instance 1. Idle costs apply; restart recovery still uses persisted status, watchdog and user retry. No new queue or feature is introduced.",10.5,13.4)
edit(39, (90,697,249,741), "Runtime service identity lacks\nVertex permission or is attached\nincorrectly",10,13)
edit(39, (257,697,538,741), "Attach easyamt-backend; grant roles/aiplatform.user; test a synthetic ADC call from Cloud Run. No key-creation policy exception or API-key fallback.",10,13)
edit(40, (90,60,249,91), "Background work suspended\nor interrupted by the platform",10,13)
edit(40, (257,60,538,91), "Always-on CPU; min/max instance 1; watchdog/retry. Restarts remain a known MVP limit.",10,13)
edit(40, (59,104,538,128), "A.5 Cloud Run deployment and identity",14,18,"bold")
edit(40, (59,128,538,435), "(1) Enable Cloud Run, Vertex AI, Artifact Registry and Secret Manager in the billed project. Keep the organization policy against service-account key creation.\n\n(2) Create easyamt-backend and grant roles/aiplatform.user in the Vertex project. Permit the deployer to attach the runtime account; do not grant deployment/admin permissions to the runtime account.\n\n(3) Build the existing Dockerfile and publish an immutable image digest. Deploy to europe-west3 with the account attached, CPU always allocated, min instances 1, max instances 1 and one uvicorn worker.\n\n(4) Set project, verified EU Vertex location, model and Vertex-mode switch. Configure Supabase secrets externally with access limited to individual secrets. Do not define GOOGLE_APPLICATION_CREDENTIALS or Google API keys.\n\n(5) Verify /healthz and /readyz. Test synthetic inference and token refresh through runtime ADC after the adapter exists; check Billing usage/credits. No application token exchange is required.\n\n(6) Keep the service private until Supabase JWT verification and user-scoped endpoints are ready. Browser invocation policy and Google runtime identity are separate controls. Review idle costs, quotas, restart recovery and content-free logs.\n\nDeployment template and detailed instructions: deploy/cloud-run.yaml and docs/cloud-run.md. Updating this document does not deploy resources.",10.5,13.4)


def tex(text):
    special = {"\\": r"\textbackslash{}", "{": r"\{", "}": r"\}", "#": r"\#",
               "$": r"\$", "%": r"\%", "&": r"\&", "_": r"\_",
               "^": r"\textasciicircum{}", "~": r"\textasciitilde{}", " ": r"\ "}
    return "".join(special.get(c,c) for c in text)


def covered(rect, edits):
    r = pymupdf.Rect(rect)
    center = (r.tl + r.br) * 0.5
    return any(pymupdf.Rect(e["rect"]).contains(center) for e in edits)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original_pdf", type=Path)
    doc = pymupdf.open(parser.parse_args().original_pdf)
    assert len(doc) == 40, "Expected the supplied 40-page SAD v1.2"
    (ROOT/"fonts").mkdir(exist_ok=True)
    fonts, definitions, metrics = {}, [], {}
    for page in doc:
        for xref, ext, kind, name, *_ in page.get_fonts():
            clean = re.sub(r"^[A-Z]{6}\+", "", name)
            if not clean or clean in fonts:
                continue
            command = "SadFont" + chr(65+len(fonts))
            fonts[clean] = command
            if ext == "ttf":
                data = doc.extract_font(xref)[3]
                file = f"font-{xref}.ttf"
                (ROOT/"fonts"/file).write_bytes(data)
                # Subset fonts without U+0020 trigger fontspec initialization errors.
                if not pymupdf.Font(fontbuffer=data).has_glyph(32):
                    from fontTools.ttLib import TTFont
                    from fontTools.ttLib.tables._g_l_y_f import Glyph
                    target = ROOT/"fonts"/file
                    tt = TTFont(target)
                    glyph_order = tt.getGlyphOrder()
                    glyph_order.append("sadspace")
                    tt.setGlyphOrder(glyph_order)
                    tt["glyf"]["sadspace"] = Glyph()
                    tt["hmtx"].metrics["sadspace"] = (tt["head"].unitsPerEm//3,0)
                    for cmap in tt["cmap"].tables:
                        if cmap.isUnicode():
                            cmap.cmap[32] = "sadspace"
                    tt.save(target)
                definitions.append(rf"\newfontfamily\{command}[Path=fonts/]{{{file}}}")
                metrics[clean] = pymupdf.Font(fontbuffer=data)
            else:
                family = "Latin Modern Roman" if any(t in name for t in ("Times","Charis")) else "Latin Modern Mono" if any(t in name for t in ("Courier","Mono")) else "Latin Modern Sans"
                definitions.append(rf"\newfontfamily\{command}{{{family}}}")
    roles = {"sans":"AnthropicSansPrint-Regular", "bold":"AnthropicSansPrint-Semibold", "mono":"AnthropicMonoPrint-Regular"}

    def line(x,y,size,font,value,color=0,width=None):
        if not value:
            return ""
        metric = metrics.get(font)
        symbols = {"→":r"\ensuremath{\rightarrow}", "←":r"\ensuremath{\leftarrow}", "·":r"\ensuremath{\cdot}"}
        encoded = "".join(tex(c) if metric is None or metric.has_glyph(ord(c)) else "{\\SadFallback "+symbols.get(c,tex(c))+"}" for c in value)
        base = rf"{{{x:.3f}}}{{{y:.3f}}}{{{size:.3f}}}{{\{fonts[font]}}}{{{color:06x}}}{{{encoded}}}"
        return (r"\SadSpan"+base+rf"{{{width:.3f}}}%") if width and value.strip() else r"\SadLine"+base+"%"

    pages, audit = [], []
    backgrounds = pymupdf.open()
    retained = 0
    for index, original in enumerate(doc):
        edits = EDITS.get(index+1,[])
        content = []
        backgrounds.insert_pdf(doc,from_page=index,to_page=index)
        background = backgrounds[-1]
        for block in original.get_text("dict")["blocks"]:
            for ln in block.get("lines",[]):
                for span in ln["spans"]:
                    font = re.sub(r"^[A-Z]{6}\+", "",span["font"])
                    aliases = {
                        "AnthropicSansPrint-Regul": "AnthropicSansPrint-RegularItalic" if span["flags"] & 2 else "AnthropicSansPrint-Regular",
                        "AnthropicSerifPrint-Regu": "AnthropicSerifPrint-Regular",
                        "AnthropicSansPrint-Semib": "AnthropicSansPrint-Semibold",
                        "AnthropicMonoPrint-Regul": "AnthropicMonoPrint-Regular",
                        "NimbusSans-Regular": "Nimbus Sans Regular",
                        "NimbusSans-Italic": "Nimbus Sans Italic",
                        "NimbusSans-Bold": "Nimbus Sans Bold",
                        "NimbusRoman-Regular": "Times-Roman",
                        "NimbusMonoPS-Regular": "Nimbus Mono PS Regular",
                        "CharisSIL": "Charis SIL Regular",
                    }
                    font = aliases.get(font,font)
                    if font not in fonts or "\ufffd" in span["text"]:
                        if covered(span["bbox"],edits):
                            background.add_redact_annot(pymupdf.Rect(span["bbox"]),fill=False)
                        continue
                    background.add_redact_annot(pymupdf.Rect(span["bbox"]),fill=False)
                    if covered(span["bbox"],edits):
                        continue
                    value = re.sub(r"Page (\d+) of (37|40)",r"Page \1 of 40",span["text"])
                    content.append(line(*span["origin"],span["size"],font,value,span["color"],span["bbox"][2]-span["bbox"][0]))
                    retained += 1
        background.apply_redactions(images=0,graphics=0)
        for e in edits:
            if not e["text"]:
                continue
            rect = pymupdf.Rect(e["rect"])
            font = roles[e["font"]]
            y = rect.y0+e["size"]
            lines = []
            for paragraph in e["text"].split("\n"):
                if not paragraph:
                    y += e["leading"]*0.45
                    continue
                current = ""
                for word in paragraph.split():
                    candidate = (current+" "+word).strip()
                    if current and metrics[font].text_length(candidate,fontsize=e["size"]) > rect.width-1:
                        lines.append((y,current))
                        y += e["leading"]
                        current = word
                    else:
                        current = candidate
                if current:
                    lines.append((y,current))
                    y += e["leading"]
            if lines and lines[-1][0]+e["size"]*0.25 > rect.y1:
                raise ValueError(f"Page {index+1}: text overflows {e['rect']}: {e['text'][:60]}")
            content.extend(line(rect.x0,y,e["size"],font,value) for y,value in lines)
            audit.append(dict(page=index+1,rect=e["rect"],text=e["text"]))
        pages.append(content)
    backgrounds.set_metadata({"title":"SAD vector layout; editable text is in main.tex"})
    backgrounds.save(ROOT/"backgrounds.pdf",garbage=4,deflate=True)
    header = r"""% EasyAmt SAD v1.3: reconstructed from v1.2; compile with XeLaTeX.
% All extractable original text is editable. Positioned lines preserve layout.
% backgrounds.pdf contains original vector rules and rare unextractable symbols.
\documentclass{article}
\usepackage[paperwidth=595.92bp,paperheight=842.88bp,margin=0pt]{geometry}
\usepackage{fontspec,graphicx,xcolor,eso-pic,tikz}
\usepackage[unicode,pdftitle={EasyAmt SAD v1.3 - Cloud Run},pdfauthor={EasyAmt}]{hyperref}
\usetikzlibrary{arrows.meta}
\pagestyle{empty}
\setlength{\parindent}{0pt}
\setlength{\unitlength}{1bp}
\newfontfamily\SadFallback{Latin Modern Sans}
\newcommand{\SadLine}[6]{\put(#1,-#2){\makebox[0pt][l]{\definecolor{sadink}{HTML}{#5}\color{sadink}\fontsize{#3bp}{#3bp}\selectfont#4#6}}}
\newcommand{\SadSpan}[7]{\put(#1,-#2){\makebox[0pt][l]{\resizebox{#7bp}{\height}{\definecolor{sadink}{HTML}{#5}\color{sadink}\fontsize{#3bp}{#3bp}\selectfont#4#6}}}}
"""
    out = [header,*definitions,r"\begin{document}"]
    diagram = (ROOT/"diagrams.tex").read_text(encoding="utf-8")
    for i,content in enumerate(pages):
        out += [f"% ===== Page {i+1} =====",r"\AddToShipoutPictureBG*{\setlength{\unitlength}{1bp}\AtPageUpperLeft{\put(0,-842.88){\includegraphics[page="+str(i+1)+r",width=595.92bp,height=842.88bp]{backgrounds.pdf}}}}",r"\AddToShipoutPictureFG*{\setlength{\unitlength}{1bp}\AtPageUpperLeft{%",r"\begin{picture}(0,0)%",*content,r"\end{picture}%","}}"]
        if i == 7:
            out.append(diagram)
        out.append(r"\null\newpage" if i < 39 else r"\null")
    out.append(r"\end{document}")
    (ROOT/"main.tex").write_text("\n".join(out),encoding="utf-8")
    (ROOT/"hosting-changes.json").write_text(json.dumps({"source_version":"1.2","output_version":"1.3","retained_text_spans":retained,"edits":audit},ensure_ascii=False,indent=2),encoding="utf-8")
    print(f"Generated {len(pages)} pages, {retained} retained spans, {len(audit)} replacements")


if __name__ == "__main__":
    main()
