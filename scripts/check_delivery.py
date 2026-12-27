"""Verify final PowerPoint packages and per-slide evidence, typography and note parity."""

import argparse, json, posixpath, re, zipfile, hashlib, collections
from pathlib import Path
from xml.etree import ElementTree as ET


def read(p):
    return Path(p).read_text(encoding="utf-8")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load(p):
    return json.loads(read(p))


def verify(run):
    run = Path(run).resolve()
    deck = load(run / "deck_manifest.json")
    total = len(deck["pages"])
    notes = {
        n["page_index"]: n["text"]
        for n in load(run / deck["notes_manifest"])["notes"]
        if n.get("text")
    }
    summary = load(run / "final/run_summary.json")
    report = {"pages": total, "notes": len(notes), "warnings": []}
    layouts = collections.defaultdict(set)
    for kind in ["editable_output", "image_only_output"]:
        count = images = evidence = 0
        with zipfile.ZipFile(summary[kind]) as z:
            names = set(z.namelist())
            require(z.testzip() is None, "Damaged zip")
            require(
                len([p for p in names if re.fullmatch(r"ppt/slides/slide\d+.xml", p)])
                == total,
                "Wrong slide count",
            )
            if notes:
                require(
                    b"notesMasterIdLst" in z.read("ppt/presentation.xml"),
                    "Missing notes master",
                )
                require("ppt/theme/theme2.xml" in names, "Missing notes theme")
            for i, page in enumerate(deck["pages"], 1):
                root = ET.fromstring(z.read(f"ppt/slides/slide{i}.xml"))
                text = [x for x in root.findall(".//{*}sp") if x.findall(".//{*}t")]
                count += len(text)
                for a in root.findall(".//{*}pPr"):
                    require(
                        a.get("algn", "l")
                        in ("l", "ctr", "r", "just", "justLow", "dist", "thaiDist"),
                        f"{i} invalid alignment",
                    )
                for a in root.findall(".//{*}bodyPr"):
                    require(
                        a.get("anchor", "t") in ("t", "ctr", "b", "just", "dist"),
                        f"{i} invalid anchor",
                    )
                if i in notes:
                    xml = ET.fromstring(z.read(f"ppt/notesSlides/notesSlide{i}.xml"))
                    actual = [
                        "".join(t.text or "" for t in p.findall(".//{*}t"))
                        for p in xml.findall(".//{*}p")
                    ]
                    require(
                        "\n".join(x for x in actual if x.strip())
                        == "\n".join(x for x in notes[i].splitlines() if x.strip()),
                        f"{kind} slide {i} notes differ",
                    )
                rels = ET.fromstring(z.read(f"ppt/slides/_rels/slide{i}.xml.rels"))
                rel = {
                    a.get("Id"): posixpath.normpath(
                        posixpath.join("ppt/slides", a.get("Target"))
                    )
                    for a in rels
                    if a.get("Type").endswith("/image")
                }
                media = [
                    rel[v]
                    for a in root.iter()
                    for k, v in a.attrib.items()
                    if k.endswith("}embed")
                ]
                inputs = {hashlib.sha256(z.read(f)).hexdigest() for f in media}
                images += len(media)
                if kind == "image_only_output":
                    require(
                        len(media) == 1 and not text, f"Slide {i} is not image only"
                    )
                    source = (
                        run / page["page_dir"] / "preview.png"
                        if summary["image_only_source"] == "preview"
                        else run / page["source_image"]
                    )
                    require(
                        hashlib.sha256(source.read_bytes()).hexdigest() in inputs,
                        f"Raster differs on page {i}",
                    )
                    continue
                p = run / page["page_dir"]
                if not (p / "authoring.json").exists():
                    continue
                a = load(p / "authoring.json")
                for fig in a["evidence"]:
                    require(
                        fig["sha256"] in inputs,
                        f"Slide {i} missing or altered evidence",
                    )
                    evidence += 1
                if a.get("background"):
                    require(
                        a["background"]["sha256"] in inputs,
                        f"Background missing on slide {i}",
                    )
                if a["page_role"] != "body":
                    continue
                require(text, f"No editable text on body page {i}")
                manifest = load(p / "manifest.json")
                for role in a["required_layout_roles"]:
                    group = "shapes" if role == "rule" else "text_boxes"
                    objs = [
                        item
                        for item in manifest[group]
                        if item.get("layout_role") == role
                    ]
                    require(len(objs) == 1, f"Slide {i} missing or repeated {role}")
                    spec = a["body_style"][role]
                    if role == "rule":
                        w, h = a["body_style"]["canvas"]
                        presentation = ET.fromstring(z.read("ppt/presentation.xml"))
                        size = presentation.find("{*}sldSz")
                        sw, sh = int(size.get("cx")), int(size.get("cy"))
                        scale = min(sw / w, sh / h)
                        x, y, bw, bh = spec["box"]
                        goal = (
                            (sw - w * scale) / 2 + scale * x,
                            (sh - h * scale) / 2 + scale * y,
                            bw * scale,
                            bh * scale,
                        )
                        matches = []
                        for shape in root.findall(".//{*}sp"):
                            sp = shape.find("{*}spPr")
                            if sp is None:
                                continue
                            fill = sp.find("{*}solidFill/{*}srgbClr")
                            if (
                                fill is None
                                or fill.get("val", "").upper()
                                != spec["fill"].strip("#").upper()
                            ):
                                continue
                            off = sp.find("{*}xfrm/{*}off")
                            ext = sp.find("{*}xfrm/{*}ext")
                            if off is None or ext is None:
                                continue
                            rect = tuple(
                                int(v)
                                for v in (
                                    off.get("x"),
                                    off.get("y"),
                                    ext.get("cx"),
                                    ext.get("cy"),
                                )
                            )
                            if all(abs(x - y) <= 2 for x, y in zip(goal, rect)):
                                matches.append(rect)
                        require(
                            len(matches) == 1, f"Missing or duplicate rule on slide {i}"
                        )
                        layouts[role].add(matches[0])
                        continue
                    value = objs[0]["text"]
                    found = [
                        x
                        for x in text
                        if "".join(t.text or "" for t in x.findall(".//{*}t")) == value
                    ]
                    require(found, f"Slide {i} missing {role}")
                    expected = spec["font_size"]
                    candidates = [
                        el
                        for el in found
                        if int(el.find(".//{*}rPr").get("sz")) == int(expected * 100)
                    ]
                    require(candidates, f"Slide {i} size mismatch for {role}")
                    el = candidates[0]
                    attrs = tuple(
                        ET.tostring(el.find(".//{*}" + k), encoding="unicode").strip()
                        for k in ["xfrm", "rPr", "pPr"]
                    )
                    layouts[role].add(attrs)
        report[kind] = {"texts": count, "pictures": images, "evidence": evidence}
    report["layout_variants"] = {k: len(v) for k, v in layouts.items()}
    require(
        all(len(x) == 1 for x in layouts.values()), "Inconsistent running text styles"
    )
    report["passed"] = True
    (run / "final/delivery_check.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("run", type=Path)
    print(json.dumps(verify(ap.parse_args().run), ensure_ascii=False))
