"""Prepare a verified image command, or restore original evidence in measured windows."""

from pathlib import Path
import argparse, json, shlex, runpy
from evidence_gate import digest, check_boxes

BASE = Path(__file__).resolve().parent


def read(p):
    return json.loads(p.read_text(encoding="utf-8"))


def save(p, obj):
    p.parent.mkdir(exist_ok=True, parents=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(p)


def build(task, n):
    sid = f"slide{n:02}"
    prompt = task / "prompts" / f"{sid}.txt"
    report = runpy.run_path(str(BASE / "validate-slide-prompt.py"))["validate"](
        prompt, n
    )
    if not report["passed"]:
        raise ValueError(report["errors"])
    meta = read(prompt.with_suffix(".references.json"))
    refs = [str(task / "slides" / (x + ".png")) for x in meta["continuity"]]
    images = []
    roles = []
    seen = set()
    for role, paths in [
        ("continuity", refs),
        ("style_only", meta["reference_images"]),
        ("evidence", [f["path"] for f in meta["figure_inputs"]]),
    ]:
        for p in paths:
            path = str(Path(p).resolve(strict=True))
            if path in seen:
                if role == "evidence":
                    raise ValueError("Duplicate evidence/reference")
                continue
            seen.add(path)
            images.append(path)
            roles.append(role)
    raw = task / "slides" / f"{sid}.png"
    cmd = [
        "editppt",
        "image",
        "edit" if images else "generate",
        "--prompt-file",
        str(prompt),
        "--size",
        "2560x1440",
        "--quality",
        "high",
        "--no-augment",
        "--out",
        str(raw),
    ]
    for image in images:
        cmd.extend(["--image", image])
    return dict(
        slide_number=n,
        prompt_sha256=digest(prompt),
        command=shlex.join(cmd),
        input_images=images,
        roles=roles,
        input_sha256=[digest(p) for p in images],
        output=str(raw),
    )


def restore(task, n):
    sid = f"slide{n:02}"
    meta = read(task / "prompts" / f"{sid}.references.json")
    inputs = build(task, n)
    if read(task / "checks" / f"{sid}inputs.json") != inputs:
        raise ValueError("Prompt or attached files changed since preflight")
    raw = Path(inputs["output"])
    result = task / "slide_results" / f"{sid}.json"
    passed = runpy.run_path(str(BASE / "validate-slide-ready.py"))["validate"](
        raw, result
    )
    if not passed["passed"]:
        raise ValueError(passed["errors"])
    job = read(result)
    if shlex.split(job["image_backend"]["tool_call"]) != shlex.split(inputs["command"]):
        raise ValueError("Recorded command differs from verified command")
    return restore_pixels(task, sid, n, raw, meta, inputs, passed)


def restore_pixels(task, sid, n, raw, meta, inputs, passed):
    from PIL import Image, ImageChops

    dest = task / "PNG" / f"{n:02}.png"
    dest.parent.mkdir(parents=True, exist_ok=True)
    evidence = meta["figure_inputs"]
    raw_hash = digest(raw)
    log = dict(
        raw_sha256=raw_hash,
        prompt_sha256=inputs["prompt_sha256"],
        evidence=[],
        warnings=passed.get("warnings", []),
    )
    if not evidence:
        import shutil

        shutil.copyfile(raw, dest)
    else:
        for f in evidence:
            if digest(f["path"]) != f["sha256"]:
                raise ValueError("Source changed after authoring")
        boxes = read(task / "qa" / f"{sid}.json")["boxes"]
        if len(boxes) != len(evidence) or not all(
            type(q) is int for box in boxes for q in box
        ):
            raise ValueError(
                "Provide exactly one measured integer xyxy window per source"
            )
        with Image.open(raw) as source:
            check_boxes(boxes, source.size)
            # Limited to replacing clinical evidence inside inspected frames of an actual generated page.
            before = source.convert("RGB")
            after = before.copy()
            for f, (x, y, r, b) in zip(evidence, boxes):
                with Image.open(f["path"]) as original:
                    from PIL import ImageOps

                    rgb = ImageOps.exif_transpose(original).convert("RGBA")
                    fitted = ImageOps.contain(
                        rgb, (r - x, b - y), Image.Resampling.LANCZOS
                    )
                    dx = x + (r - x - fitted.width) // 2
                    dy = y + (b - y - fitted.height) // 2
                    after.paste("white", (x, y, r, b))
                    after.paste(fitted, (dx, dy), fitted.getchannel("A"))
                    log["evidence"].append(
                        dict(
                            f,
                            actual_frame_xyxy=[x, y, r, b],
                            inserted_xywh=[dx, dy, *fitted.size],
                        )
                    )
            after.save(dest)
            with Image.open(dest) as exported:
                delta = ImageChops.difference(before, exported)
                for box in boxes:
                    delta.paste("black", tuple(box))
                if delta.getbbox():
                    raise ValueError("Unexpected change outside the evidence areas")
    log.update(output=str(dest), png_sha256=digest(dest))
    save(task / "checks" / f"{sid}export.json", log)
    return log


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["prepare", "restore"])
    p.add_argument("task", type=Path)
    p.add_argument("page", type=int)
    args = p.parse_args()
    task = args.task.resolve()
    if args.action == "prepare":
        info = build(task, args.page)
        (task / "slides").mkdir(exist_ok=True)
        log = task / "checks" / f"slide{args.page:02}inputs.json"
        if log.exists() and read(log) != info and Path(info["output"]).exists():
            raise SystemExit("Archive previous output and review files before retrying")
        save(log, info)
        print(info["command"])
    else:
        print(json.dumps(restore(task, args.page), ensure_ascii=False))
