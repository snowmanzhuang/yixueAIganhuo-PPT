"""Bind approved page assets, layout and speaker notes before dispatching a page worker."""

from pathlib import Path
import argparse, json, re
from authoring import role
from evidence_gate import digest


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def save(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def make_notes(plan):
    level = plan.get("deck", {}).get("notes_mode", "detailed")
    if level not in {"none", "brief", "detailed"}:
        raise ValueError("notes_mode must be detailed, brief or none")
    notes = []
    warnings = []
    seen = {}
    for n, s in enumerate(plan["slides"], 1):
        if s["slide_number"] != n:
            raise ValueError("Slide numbers must be continuous")
        if level == "none":
            continue
        text = "\n".join(
            t.strip() for t in s.get("speaker_notes_zh", "").splitlines() if t.strip()
        )
        if not text or text == s["title"]:
            raise ValueError(f"Empty speaker notes on slide {n}")
        if text in seen:
            raise ValueError(f"Repeated notes: {seen[text]} and {n}")
        seen[text] = n
        if (
            level == "detailed"
            and role(s) == "body"
            and len(re.sub(r"\s+", "", text)) < 140
        ):
            warnings.append(f"第{n}页备注较短，核对读图依据和容易误判之处。")
        notes.append(dict(page_index=n, text=text))
    return dict(source="plans/ppt_plan.json", notes=notes, review_warnings=warnings)


def bind(task, run):
    plan = read(task / "plans/ppt_plan.json")
    deck = read(run / "deck_manifest.json")
    notes = make_notes(plan)
    seen = set()
    staged = []
    if deck.get("input_type") not in ("image", "images"):
        raise ValueError(
            "Only bind authored slide PNGs, never replace existing presentation notes"
        )
    for page in deck["pages"]:
        i = page["page_index"]
        if page.get("source_page", i) != i or i in seen:
            raise ValueError("Append validated images in slide-number order")
        seen.add(i)
        sid = f"slide{i:02}"
        s = plan["slides"][i - 1]
        p = run / page["page_dir"]
        meta = read(task / "prompts" / f"{sid}.references.json")
        audit = read(task / "checks" / f"{sid}export.json")
        if (
            digest(task / "prompts" / f"{sid}.txt") != audit["prompt_sha256"]
            or meta["prompt_sha256"] != audit["prompt_sha256"]
        ):
            raise ValueError(f"{sid}: prompt changed")
        from PIL import Image, ImageChops

        original = task / "PNG" / f"{i:02}.png"
        if digest(original) != audit["png_sha256"]:
            raise ValueError(f"{sid}: unexpected export")
        with Image.open(original) as a, Image.open(run / page["source_image"]) as b:
            if (
                a.size != b.size
                or ImageChops.difference(a.convert("RGB"), b.convert("RGB")).getbbox()
            ):
                raise ValueError(f"{sid}: page order or image mismatch")
        if len(audit["evidence"]) != len(s.get("asset_bindings", [])):
            raise ValueError("Evidence count mismatch")
        for item, source in zip(audit["evidence"], s.get("asset_bindings", [])):
            if digest(source["path"]) != item["sha256"]:
                raise ValueError("Evidence source changed")
        body = meta["page_role"] == "body"
        style = meta["body_style"] if body else None
        if body and not style:
            raise ValueError("Set deck.body_style before building slides")
        required = ["title"] if body else []
        if body and s.get("display_number", str(i)):
            required.append("number")
        if body and s.get("footer_citation"):
            required.append("citation")
        if body and style.get("rule"):
            required.append("rule")
        policy = dict(
            page_role=meta["page_role"],
            required_layout_roles=required,
            body_style=style,
            evidence=audit["evidence"],
            title=s["title"],
            screen_text=s["screen_text"],
            display_number=s.get("display_number", f"{i:02}" if body else ""),
            display_takeaway=s.get("display_takeaway", ""),
            footer_citation=s.get("footer_citation", ""),
        )
        background = plan.get("deck", {}).get("body_background")
        if background is None and Path(meta["style_json"]).name.startswith("010_"):
            background = Path(__file__).resolve().parents[1] / "assets/010-body.png"
        if body and background:
            policy["background"] = dict(
                path=str(Path(background).resolve()), sha256=digest(background)
            )
        if (
            (p / "authoring.json").exists()
            and read(p / "authoring.json") != policy
            and (p / "manifest.json").exists()
        ):
            raise ValueError(
                f"{sid}: changed after reconstruction, re-validate affected page before proceeding"
            )
        staged.append((p / "authoring.json", policy))
    for path, policy in staged:
        if not path.exists() or read(path) != policy:
            save(path, policy)
    notes["notes"] = [n for n in notes["notes"] if n["page_index"] in seen]
    save(run / "notes_manifest.json", notes)
    save(
        run / "authoring_status.json",
        dict(
            expected=len(plan["slides"]), bound=len(staged), notes=len(notes["notes"])
        ),
    )
    print(
        json.dumps(
            dict(
                pages=len(staged),
                notes=len(notes["notes"]),
                warnings=notes["review_warnings"],
            ),
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", type=Path)
    parser.add_argument("run", type=Path)
    opts = parser.parse_args()
    bind(opts.task.resolve(), opts.run.resolve())
