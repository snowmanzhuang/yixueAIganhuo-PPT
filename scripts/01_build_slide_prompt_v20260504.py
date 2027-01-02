#!/usr/bin/env python3
from __future__ import annotations

import sys
import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any

SKILL_ROOT = Path(__file__).resolve().parents[1]
STYLE_DIR = SKILL_ROOT / "references"
DEFAULT_STYLE_JSON = STYLE_DIR / "001_通用医学汇报PPT风格提示词.json"
STYLE_FILE_RE = re.compile(r"^(?P<index>\d{3})_(?P<name>.+)\.json$")


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.expanduser().read_text(encoding="utf-8"))


def available_style_files() -> list[Path]:
    return sorted(STYLE_DIR.glob("[0-9][0-9][0-9]_*.json"))


def style_display(path: Path) -> str:
    match = STYLE_FILE_RE.match(path.name)
    if not match:
        return path.stem
    return f"{match.group('index')} {match.group('name')}"


def format_style_options(paths: list[Path]) -> str:
    if not paths:
        return f"No numbered style JSON files found in {STYLE_DIR}"
    return "\n".join(f"- {style_display(path)} ({path})" for path in paths)


def resolve_style_json(selector: str | None) -> Path:
    if not selector:
        return DEFAULT_STYLE_JSON

    raw = str(selector).strip()
    if not raw:
        return DEFAULT_STYLE_JSON

    path_like = Path(raw).expanduser()
    path_candidates = [path_like]
    if not path_like.is_absolute():
        path_candidates.append(STYLE_DIR / raw)
    for candidate in path_candidates:
        if candidate.exists() and candidate.is_file():
            return candidate.resolve()
    if path_like.name == "通用医学汇报PPT风格提示词.json":
        return DEFAULT_STYLE_JSON.resolve()

    styles = available_style_files()
    if raw.isdigit():
        wanted = raw.zfill(3)
        matches = [path for path in styles if path.name.startswith(f"{wanted}_")]
    else:
        wanted = raw.casefold()
        exact = [
            path
            for path in styles
            if path.name.casefold() == wanted or path.stem.casefold() == wanted
        ]
        matches = exact or [
            path
            for path in styles
            if wanted in path.name.casefold() or wanted in path.stem.casefold()
        ]

    if len(matches) == 1:
        return matches[0].resolve()
    if len(matches) > 1:
        raise SystemExit(
            f"Ambiguous style selector: {selector}\n"
            f"Matches:\n{format_style_options(matches)}"
        )
    raise SystemExit(
        f"Style selector not found: {selector}\n"
        f"Available styles:\n{format_style_options(styles)}"
    )


def describe_style(
    style_json: Path, style: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Resolve a bundled style-only reference relative to its JSON, not the cwd."""
    style_json = style_json.resolve()
    style = load_json(style_json) if style is None else style
    metadata = style.get("metadata", {})
    reference_value = metadata.get("visual_reference")
    images: list[str] = []
    roles: list[dict[str, str]] = []
    if reference_value:
        reference = Path(reference_value).expanduser()
        if not reference.is_absolute():
            reference = style_json.parent / reference
        reference = reference.resolve()
        if not reference.is_file():
            raise SystemExit(f"Style visual reference not found: {reference}")
        images.append(str(reference))
        roles.append(
            {
                "path": str(reference),
                "role": "style_only",
                "instructions": metadata.get("visual_reference_role")
                or "仅参考背景过渡、配色、字阶、白色卡片与图标体系；不沿用样张文字、科研图或页码，不作为医学证据。",
            }
        )
    return {
        "body_style": style.get("body_style"),
        "style_json": str(style_json),
        "style_name": metadata.get("name", style_json.stem),
        "reference_images": images,
        "reference_roles": roles,
    }


def find_slide(plan: dict[str, Any], slide_id: str) -> dict[str, Any]:
    for slide in plan.get("slides", []):
        if slide.get("slide_id") == slide_id:
            return slide
    raise SystemExit(f"Slide not found in plan: {slide_id}")


def build_prompt(plan, style, slide, slide_number, style_reference=None):
    if str(SKILL_ROOT / "scripts") not in sys.path:
        sys.path.insert(0, str(SKILL_ROOT / "scripts"))
    from authoring import compile_page

    return compile_page(
        plan,
        style,
        slide,
        slide_number,
        style_reference if style_reference is not None else {},
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build a detailed GPT Image 2.6 slide prompt from ppt_plan.json and selected style JSON keys."
    )
    parser.add_argument(
        "style_selector",
        nargs="?",
        help="Optional style selector: 001, 1, filename, name fragment, or JSON path. Defaults to 001.",
    )
    parser.add_argument(
        "--style",
        dest="style_option",
        help="Optional style selector. Takes precedence over positional style_selector.",
    )
    parser.add_argument(
        "--style-json",
        help="Backward-compatible style JSON path or selector. Takes precedence over --style and positional style_selector.",
    )
    parser.add_argument("--neon", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument(
        "--list-styles",
        action="store_true",
        help="List available numbered style JSON files and exit.",
    )
    parser.add_argument(
        "--describe-style",
        action="store_true",
        help="Print the selected style JSON and resolved style-only image references as JSON; no plan required.",
    )
    parser.add_argument("--plan", help="Path to ppt_plan.json")
    parser.add_argument("--slide-id")
    parser.add_argument("--slide-number", type=int)
    parser.add_argument("--out")
    args = parser.parse_args()

    if args.list_styles:
        print(format_style_options(available_style_files()))
        return

    style_selector = args.style_json or args.style_option or args.style_selector
    style_json = resolve_style_json(style_selector)
    style = load_json(style_json)
    style_reference = describe_style(style_json, style)
    if args.describe_style:
        print(json.dumps(style_reference, ensure_ascii=False, indent=2))
        return

    missing = [
        name
        for name in ["plan", "slide_id", "slide_number", "out"]
        if getattr(args, name) in (None, "")
    ]
    if missing:
        parser.error(
            "missing required arguments: "
            + ", ".join(f"--{name.replace('_', '-')}" for name in missing)
        )

    plan = load_json(Path(args.plan))
    slide = find_slide(plan, args.slide_id)
    prompt = build_prompt(plan, style, slide, args.slide_number, style_reference)
    style_reference.update(
        slide_number=args.slide_number,
        slide_id=args.slide_id,
        prompt_sha256=hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
        style_sha256=hashlib.sha256(style_json.read_bytes()).hexdigest(),
    )
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(prompt.encode("utf-8"))
    # Always refresh the sidecar, including an empty image list for legacy styles,
    # so a reused output filename cannot retain a previous artist reference.
    out.with_suffix(".references.json").write_text(
        json.dumps(style_reference, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(out)


if __name__ == "__main__":
    main()
