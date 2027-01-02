"""Compile a display-only slide brief. Never serialize the entire authoring plan."""

from pathlib import Path
import json, re
from evidence_gate import digest, review


def role(slide):
    r = str(slide.get("role", "")).lower()
    if r in {"closing", "thanks", "acknowledgement", "结尾", "致谢", "结束页"}:
        return "closing"
    if r in {"cover", "封面"} or (
        slide.get("slide_number") == 1 and r in {"title", "", "封面页"}
    ):
        return "cover"
    return "body"


def compile_page(plan, style, s, n, ref):
    if s.get("slide_number") != n or not s.get("title") or not s.get("slide_id"):
        raise ValueError("Check slide_number, slide_id and title")
    review(s)
    typ = role(s)
    body = typ == "body"
    if typ == "closing" and s.get("asset_bindings"):
        raise ValueError("An evidence summary is a body slide, not an acknowledgement")
    labels = s.get("screen_text")
    if not isinstance(labels, list) or not all(
        isinstance(v, str) and v.strip() for v in labels
    ):
        raise ValueError(
            "screen_text must contain only visible strings, in reading order"
        )
    zones = s["layout_regions"]
    if (
        not all(zones.get(k) for k in ("header", "main", "footer"))
        or len(re.findall(r"\d+", zones["main"])) < 4
    ):
        raise ValueError("Describe header, measured main geometry and footer")
    figs = s.get("asset_bindings", [])
    meta = plan.get("deck", {})
    mode = meta.get("notes_mode", "detailed")
    notes = s.get("speaker_notes_zh")
    if mode not in {"detailed", "brief", "none"}:
        raise ValueError("Invalid notes_mode")
    if mode != "none" and (
        not isinstance(notes, str)
        or not notes.strip()
        or notes.strip() == s["title"].strip()
    ):
        raise ValueError("Missing meaningful speaker_notes_zh")
    fixed = meta.get("body_style") or style.get("body_style")
    if body and not fixed:
        raise ValueError(
            "Custom styles require deck.body_style or a body_style in the style JSON"
        )
    ref["body_style"] = fixed
    ref["page_role"] = typ
    roles = []
    seen = set()
    for raw in ref.get("reference_roles", []) + [
        dict(
            path=p,
            role="style_only",
            instructions="仅参考布局层次、字号比例、分组和间距，不继承示例内容、数据、标识或页码。",
        )
        for p in s.get("style_reference_images", [])
    ]:
        path = Path(raw["path"]).expanduser().resolve(strict=True)
        if not path.is_file():
            raise ValueError("Missing style reference " + str(path))
        if path not in seen:
            roles.append(dict(raw, path=str(path), sha256=digest(path)))
            seen.add(path)
    ref.update(
        reference_images=[x["path"] for x in roles],
        reference_roles=roles,
        figure_inputs=[],
    )
    if len({Path(f["path"]).resolve() for f in figs}) != len(figs):
        raise ValueError("Duplicate figure in one slide")
    refs = []
    for i in range(1, min(3, n)):
        refs.append(
            f"附图{len(refs) + 1}：slide{i:02}，只继承配色、边饰、字阶和插图线宽，勿复制内容、人物或分栏。"
        )
    ref["continuity"] = [f"slide{i:02}" for i in range(1, min(3, n))]
    for r in roles:
        refs.append(f"附图{len(refs) + 1}：风格样张。{r['instructions']}")
    for i, f in enumerate(figs, 1):
        path = Path(f["path"]).resolve(strict=True)
        if path in seen or digest(path) in {r["sha256"] for r in roles}:
            raise ValueError("Evidence and style sample must be distinct")
        x, y, w, h = f["bbox_pct"]
        refs.append(
            f"附图{len(refs) + 1}：证据图{i}，{f['citation']}。左上角({x}%,{y}%)，宽{w}%，高{h}%。原件独立方角图窗，原图内部文字和箭头保留，图窗外标注，不要圆角裁切、覆盖、调序或改画。"
        )
        ref["figure_inputs"].append(
            dict(
                path=str(path),
                sha256=digest(path),
                citation=f["citation"],
                bbox_pct=f["bbox_pct"],
            )
        )
    screen = dict(
        title=s["title"],
        labels=labels,
        page=s.get("display_number", f"{n:02}" if body else ""),
        takeaway=s.get("display_takeaway", ""),
        source=s.get("footer_citation", ""),
    )
    blocks = [
        "为 GPT Image 2.6 生成一张完整的 16:9 中文医学学术 PowerPoint 幻灯片，正视图。只输出该 PPT 页面。",
        "## 1. 本页 PPT 计划与可见文字",
        f"slide_id={s['slide_id']}，slide_number={n}。只显示下列值和证据原图既有内容，不排印字段名、引号、提示词。不增加段落或重复标题。空值不显示。",
        json.dumps(screen, ensure_ascii=False),
        "## 2. 布局与视觉关系",
        *[zones[k] for k in ("header", "main", "footer")],
        s["visual_intent"],
        "避免：" + s["avoid"],
        "先表现本页关键对照、时序或因果关系。图标小而有义，不用巨型图标填空，不强制均分卡片，不固定添加结论框。",
        "## 3. 参考材料、医学证据与风格",
        *refs,
    ]
    keys = s.get("generation_keys", {})
    ill = bool(
        keys.get("illustration")
        or s.get("scientific_illustration_needed")
        or s.get("content", {}).get("scientific_illustration_needed")
    )
    if typ == "closing" and not labels:
        blocks.append(
            "结束页仅用计划内致谢标题，不擅自增加英文、署名、日期或其他文字。"
        )
    selected = {
        "global": list(style["global"]),
        "illustration": [
            "scientific_illustration_style",
            "embedded_scientific_illustration",
        ]
        if ill
        else [],
        "asset_embedding": ["preserve_original_asset"]
        if figs
        else (["cover_no_asset"] if typ == "cover" else []),
        "closing": ["acknowledgement_slide"] if typ == "closing" else [],
        "negative_constraints": ["avoid_fake_metadata"],
    }
    for group, items in selected.items():
        for key in dict.fromkeys(items + list(keys.get(group, []))):
            if group == "asset_embedding" and (
                key == "cover_no_asset"
                and figs
                or key == "preserve_original_asset"
                and not figs
            ):
                continue
            blocks.append(f"[{group}.{key}]\n" + style[group][key])
    if body and fixed:
        w, h = fixed["canvas"]
        blocks.append(
            f"在正文标题、页码、引文位置上，下述母版参数优先于示例和其他一般描述。本套正文固定位置。以下为 {w}×{h} 设计坐标，按输出等比换算，字号为标准宽屏PPT磅数。只出现此页实际提供的文字。"
        )
        for key, label in [
            ("title", "主标题"),
            ("number", "页码"),
            ("rule", "标题短线"),
            ("citation", "文献"),
        ]:
            if key not in fixed:
                continue
            item = fixed[key]
            blocks.append(
                f"{label} 左上宽高 {item['box']}，{item.get('font', '')} {item.get('font_size', '')} {item.get('color', item.get('fill', ''))}，"
                + {"ctr": "居中", "l": "左对齐", "r": "右对齐"}.get(
                    item.get("align"), ""
                )
            )
    blocks += [
        "## 4. 页面生成硬性要求",
        "画布为16:9横版，安全边距内网格对齐。中文为主，英文仅用于必要术语、原图和文献，引用低调清晰。不得制造虚假作者、医院、日期、样本量、P 值、统计结果或引用。科学图须符合真实解剖关系。禁止虚构影像、病理和截图。",
        "请将随本 prompt 提供的原始图片作为真实医学证据嵌入本页对应区域，不要重画、不要替换为相似伪图、不要改变其医学内容。必须严格保持原始图片的宽高比例，不要拉伸、压扁、变形，也不要为了填满版面而裁切成不同宽高比；如版面区域比例不一致，请等比例缩放后用留白、细框或内边距适配。"
        if figs
        else "未提供原始 Figure，不合成临床照片或拟真扫描图。只画本页明确要求的元素，勿额外补字。",
        "## 5. 连续性规则",
    ]
    if n == 1:
        blocks.append("建立本套视觉母版。")
    else:
        key = "slide2_inherit_slide1" if n == 2 else "slide3_plus_inherit_slide1_slide2"
        blocks.append("[continuity." + key + "]\n" + style["continuity"][key])
    blocks.append(
        "模板决定视觉语言，本页计划决定信息结构。正文的页眉、标题、页码、引文位置与本套规范一致。封面和致谢不使用正文装饰条。示例中未列入本页可见文字的内容一律忽略。"
    )
    result = "\n\n".join(blocks) + "\n"
    if any(
        k in result
        for k in [
            "speaker_notes_zh",
            "/Users/",
            "/home/",
            "bbox_pct",
            "generation_keys",
        ]
    ):
        raise ValueError("Unexpected internal metadata in prompt")
    return result
