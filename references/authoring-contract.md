# 医学课件的制作与验收

适用于 001–027。按用户选定的模板使用对应的配色、字体与装饰。默认仍为 001。010 采用已确认的秋叶麦田样式。使用 editppt 的运行环境执行脚本（用 editppt doctor 查看 cli python），其中包含 PyMuPDF、Pillow 和 numpy。下文以 S 表示技能根目录、T 表示本次独立任务目录、R 表示 editppt 任务目录，均用绝对路径。

## 证据先行

1. 用 `python "$S/scripts/evidence_index.py" <PDF...> --out "$T/source_candidates.json"` 找候选图表。此脚本只找标题线索。检查 PDF 原页与图例，补查扫描页、跨页图注、矢量图、表格和子图。分别记入 figure_inventory.json，列出来源、用途、未选理由。非 PDF 的用户材料保留文件和定位信息。没有素材时不要虚构来源。
2. 先问本页要让听众看出什么，再选能回答它的原始证据。病例、读片、病理和原始数据优先放原件，示意图在旁解释。不要为覆盖率硬塞无关图。原表过密时按有意义的行列节选并标明，保留表头、单位、必要脚注。连续病例与不同患者对照分开讲。
3. 每页写 evidence_review 对象，含 required 布尔值、reason、alternatives。要求真实材料时 required=true。确无对应证据时说明具体缺项，不允许用模型生成的临床资料替代。asset_bindings 是数组，按附图顺序逐个记录 path、citation、locator、bbox_pct（整页左、上、宽、高的百分数）及 source_pdf + source_page（从1起），或 source_file。文件用绝对路径。PDF 推荐再记 clip_pt 或 xref。先确保比例、可读性、矩形独立无重叠。
4. 模板样张不是临床证据。原课件含 GIF 时优先用 PowerPoint 原生渲染，核查空白图窗，选择有内容的静态帧。逐页选择布局相宜样张，记录 style_reference_images。画家模板 020–027 的内置样张由生成器自动合并。

## 页面计划和讲稿

- deck 包含 style_selector、受众、语言、讲课时长、目标页数、notes_mode 和可选 body_style。默认 detailed。用户明确要求简短或不要备注时分别使用 brief 或 none。封面、致谢属于总页数。扩展已有课件时遵循用户指定的保留或重排范围。
- 每页使用 slide_id、slide_number、role、title、core_message、references、footer_citation、layout_regions（header/main/footer）、visual_intent、avoid、screen_text、display_takeaway、asset_bindings、evidence_review、style_reference_images、speaker_notes_zh、depends_on、generation_keys。正文 role=body 或章节业务角色。封面 cover，单独致谢 closing。含证据的总结仍是正文。封面与致谢默认无编号。正文 display_number 可定制，默认两位实际页序。screen_text 仅含按阅读顺序排列的可见短句与短标签，标题、页码、结论和脚注另有字段。必要时将署名、单位、日期写入可见短句。不得套用其他课件的真实人名和单位。
- main 写明确的百分比坐标、主次比例、层级、图序、箭头方向、标注落点和需要对齐的比较基准。先规划时间轴、对照、分叉、影像局部、病例随访或结果图谱，再分配空间。避免一律等分、巨型图标、重复人物和通栏结论。正文尽量少字，信息由图组和演讲备注承载。页眉页脚使用对应 JSON 顶层 body_style，允许用户通过 deck.body_style 整体替换。尺寸按标准宽屏磅值和 canvas 设计坐标计算。标题过长应精炼或全套统一调整，不能某页单独缩小。正文页如需公用底图，deck.body_background 指向干净的真实底图。010 默认使用内置无字水彩底图，用户指定其他背景时显式覆盖或设为 false。
- **详细演讲备注**应是能直接讲的自然中文。正文通常 180–280 字，用 2–3 段，复杂病例可酌情增加。按总时长、听众和每页实际内容调整。封面简短引入，结尾自然收束。讲清页面要回答的问题、读图顺序与标记、可观察事实、判断依据、鉴别或局限，再自然转到下页。原表点明分母、单位、比较条件或脚注中真正影响解释之处。历史分类与现行术语分清。只解释实际出现且有出处的标记，缺失的数据与病史不可编造。不得逐字复述标题或照抄图注，避免机械口头禅、舞台指令、制作说明和统一凑字数。完成后用实际成图回核备注。备注与内部审稿材料不进生图提示。
- 计划使用同一次选择的模板。新增模式不需要 --neon；旧参数只作为兼容别名。以 examples/ppt_plan.example.json 为结构参考。

## 执行顺序

1. 按页运行 `python "$S/scripts/01_build_slide_prompt_v20260504.py" 010 --plan "$T/plans/ppt_plan.json" --slide-id slide02 --slide-number 2 --out "$T/prompts/slide02.txt"`，按实际模板与页码替换。然后用 validate-slide-prompt.py 校验。不要手改成品提示词或引用清单。失败时修正计划、重新生成。当前模板的风格键按需完整展开，禁止事后裁掉硬性要求。
2. 每个生图 worker 运行 `python "$S/scripts/slide_delivery.py" prepare "$T" 2`，执行打印出的 editppt image 命令，保持真实参数，按原有模板写 slide_results/slide02.json，image_backend.tool_call 为命令本身。实际返回分辨率写入结果。确认前页参考、样张、医学原图按三组排序。每张实看全尺寸，核对字形、语义、单位、图序、脚注和避让。无证据页不需要测框。
3. 原始 PNG 先走 validate-slide-ready.py。有证据时，由本页 worker 在 qa/slide02.json 记录 {"boxes":[[x1,y1,x2,y2]]}，按绑定顺序填写实际整图像素矩形。不能直接套百分比，不能盖住框外文字。运行 `python "$S/scripts/slide_delivery.py" restore "$T" 2`。仅将审核过的原始证据等比复位至真实生图，不另画整页。检查图框边界、清晰度、裁切、箭头与残留。不能可靠复位时退回修正。保留 slides、PNG、checks 下的原件与导出记录，重试需归档旧版与理由。PNG-only 交付 PNG 目录，报告实际尺寸与原图复位。
4. 完整 PPTX 用经核验的 PNG/01.png 等作为 prepare 与 add-page 输入。按编号顺序入队，后续生图仍可并发。每次新页入队后，在分派相应 page worker **之前**运行 `python "$S/scripts/bind_authoring.py" "$T" "$R"`。它核对来源、写 authoring.json 及 notes_manifest.json，并提示短备注。若输入是直接转换的既有幻灯片，保持原始母版和备注，不运行此步骤，除非明确要求重排或重写备注。
5. 正文 page worker 按 authoring.json 设置 layout_role，复制公用背景和原件，保持逐图可移动性。若底图已经包含页眉页脚装饰，勿重复叠加。页内可编辑文字原生重建，原图内字保留。不要把影像作为背景的一部分。仍按现有分图、校验、调度、record 和 finalize 流程执行。
6. 收尾核对两版页数、备注、原图及真实 PowerPoint 打开效果。源图版按 source 导出。如需两版严格同版式，先用 PowerPoint 原生渲染可编辑版，将逐页渲染存为各页 preview.png 后以 --image-only-source preview 再次 finalize。保持经过验收的图片副本可追溯。不得把“结构校验通过”说成“实际打开通过”。
