"""Shared body frame. Pure transforms, never infer a role from a shape's position."""

import json, hashlib
from pathlib import Path


def load_page(path):
    path = Path(path)
    manifest = json.loads(path.read_text(encoding="utf-8"))
    contract = path.parent / "authoring.json"
    if contract.is_file():
        policy = json.loads(contract.read_text(encoding="utf-8"))
        required = [a["sha256"] for a in policy.get("evidence", [])]
        if policy.get("background"):
            required.append(policy["background"]["sha256"])
        if required:
            embedded = {
                hashlib.sha256((path.parent / q["path"]).read_bytes()).hexdigest()
                for q in manifest.get("images", [])
            }
            if set(required) - embedded:
                raise ValueError(
                    f"{path}: missing or altered source image or shared background"
                )
        if policy["page_role"] == "body":
            manifest["body_style"] = policy["body_style"]
            manifest["required_layout_roles"] = policy["required_layout_roles"]
        else:
            manifest.pop("body_style", None)
    return manifest


def apply_body_style(m):
    style = m.get("body_style")
    if not style:
        return
    w, h = style["canvas"]
    sw = float(m["slide"]["width"])
    sh = float(m["slide"]["height"])
    scale = min(sw / w, sh / h)
    left, top = (sw - w * scale) / 2, (sh - h * scale) / 2
    seen = set()
    for group in ("text_boxes", "shapes"):
        for item in m.get(group, []):
            role = item.get("layout_role")
            if not role:
                continue
            if (
                role not in style
                or role in seen
                or role not in {"title", "number", "citation", "rule"}
            ):
                raise ValueError(
                    f"Unknown, missing style or duplicate layout_role: {role}"
                )
            seen.add(role)
            spec = style[role]
            x, y, bw, bh = spec["box"]
            if not (0 <= x < x + bw <= w and 0 <= y < y + bh <= h):
                raise ValueError(f"Invalid body_style box: {role}")
            item.update(
                left=left + scale * x,
                top=top + scale * y,
                width=scale * bw,
                height=scale * bh,
            )
            if role == "rule":
                if group != "shapes" or item.get("type") != "rect":
                    raise ValueError("Use a thin native rect as header rule")
                item.update(fill=spec["fill"], stroke=None, stroke_width=0)
                for k in (
                    "radius",
                    "corner_radius",
                    "source_corner_radius_px",
                    "rotation",
                ):
                    item.pop(k, None)
                continue
            if (
                group != "text_boxes"
                or item.get("runs")
                or item.get("paragraphs")
                or not item.get("text")
            ):
                raise ValueError(
                    "Use a single plain native text box for each running text role"
                )
            for k in ("font", "font_size", "color", "bold", "align"):
                item[k] = spec[k]
            item.pop("rotation", None)
            item.update(
                valign="ctr", fit_text=False, wrap="none", autofit="none", italic=False
            )
            if (
                float(item["font_size"]) <= 0
                or float(item["font_size"]) > item["height"] * 72
            ):
                raise ValueError(f"Invalid font size for {role}")
    missing = set(m.get("required_layout_roles", [])) - seen
    if missing:
        raise ValueError(f"Missing marked objects: {sorted(missing)}")
