"""Find possible PDF figures and tables, including vector artwork; do not infer relevance automatically."""

from pathlib import Path
import argparse, json, re
import fitz

LABEL = re.compile(
    r"^(?:fig(?:ure)?s?\.?|table|plate|box|图|表)\s*(?:[A-Za-z]?\d+(?:[.:-]\d+)*[a-zA-Z]?|[IVX]+)\b",
    re.I,
)


def scan(p):
    candidates = []
    with fitz.open(p) as pdf:
        for n, page in enumerate(pdf, 1):
            blocks = page.get_text("blocks", flags=fitz.TEXTFLAGS_TEXT)
            found = []
            for b in blocks:
                txt = " ".join(b[4].split())
                m = LABEL.match(txt)
                if not m:
                    continue
                found.append(
                    dict(label=m.group(), snippet=txt[:190], caption_rect=list(b[:4]))
                )
            if found:
                candidates.append(
                    dict(
                        pdf_page=n,
                        captions=found,
                        embedded_images=len(page.get_images()),
                    )
                )
        return dict(source_pdf=str(p.resolve()), pages=len(pdf), candidates=candidates)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("sources", type=Path, nargs="+")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    items = [scan(p) for p in args.sources]
    args.out.write_text(json.dumps(items, ensure_ascii=False, indent=2))
    print(
        "PDFs:",
        len(items),
        "candidate pages:",
        sum(len(i["candidates"]) for i in items),
    )
