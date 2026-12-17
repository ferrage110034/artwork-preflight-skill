# 好任务

**任务类型**：S06｜规范导出与文件检查——科研图稿交稿前的规范导出与文件自检。

**适用对象与场景**：已有可信 Matplotlib 作图代码、需要按期刊或会议要求交稿的研究人员。作图软件里预览正常，并不保证导出文件能打开、物理尺寸正确、文字仍是嵌入字体；交稿前必须检查导出的**成品文件本身**。

**典型输入**：
- 技术要求配置 JSON（`file_name`、`format`、物理尺寸、分辨率、颜色模式、压缩方式、字体、透明度、线宽、文件大小限制等）；
- 提供无参 `make_figure()`（返回 Matplotlib Figure）的 Python 脚本；
- 平台 `/input/case.json`，内含 `case_id` 与 `output_contract`。

**期望产出**：按 `file_name` 命名的单份 TIFF/PDF/EPS；含 `required/measured/pass` 与 `all_pass` 汇总的 `preflight.json`；按 `output_contract` 动态填写、含 `case_id` 的 `result.json`。

**明确不处理**：不重算科学数据、不改结论、不修复未知来源的低清像素、不做印厂色彩校样；不处理非 Matplotlib 生成的图稿；不把改文件头 dpi 标签或插值放大谎称「恢复原生高分辨率细节」；未在外部软件中实际运行测试的，不声明该软件兼容。

**为什么值得做**：这类失配（边缘裁切、特殊符号缺失、尺寸/分辨率/颜色/字体不符、文件打不开）在真实交稿流程中高频出现且肉眼难以稳定发现，自动化实测+逐项报告能把「看起来没问题」变成「有证据地合格」。

# 好作品

**分工**：
- `SKILL.md`：入口，说明字段映射、运行环境、复核与失败处理、契约交付。含有效的 `name`/`description` YAML frontmatter。
- `export_artwork.py`：核心运行时入口。读规范 → `runpy` 调 `make_figure()` → 固定画幅、按实际渲染边界调整边距、按需提高线宽/字号 → 按 `output_contract` 导出并如实填写 `result.json`。
- `inspect_art.py`：对成品**重新解码**取证——TIFF 从像素数与双轴分辨率标签反推物理尺寸、颜色通道与压缩号；PDF 从页面、字体程序、绘制路径、内嵌图像与变换矩阵取证；EPS 解析 DSC 框与 Type 42 字体程序，用 Ghostscript 渲染并在回放 PDF 上测量。
- `references/RULES.md`：格式/单位/容差/判据规则。`tests/`：自测。`benchmarks/`：可复算对照。

**主要步骤与判断规则**：
1. 先从 `case.json` 抄 `output_contract` 与 `case_id` 成待验表；
2. 读规范，调用 `make_figure()`，固定物理画幅导出；
3. 对成品逐项实测：格式/扩展名、可读性、物理尺寸、dpi、颜色模式、压缩、字体嵌入、矢量保留、线宽、字号、透明、文件大小、边缘接触、版面溢出；
4. `preflight.json` 的 `all_pass` = 所有单项的合取；未知要求不默认通过；
5. `result.json` 按 `output_contract` **动态**逐字段映射（`case_id`、`status`、`file_name`、`format`、`preflight`、`evidence`、`dpi`、`width_mm`、`sources`、`uncertainty` 等），`_contract` 记录 `mapped`/`missing`；量测不到的不编造，`status` 降级为 `partial`。

**调用与复用**：
```sh
python -B export_artwork.py 要求.json 作图脚本.py 输出目录 [/input/case.json]
```
换新案例只需提供符合约定技术规范的 JSON 与含 `make_figure()` 的脚本；契约字段按 `case.json` 自动映射，平台契约变化无需改代码。

**关键设计选择**：`result.json` **不硬编码字段清单**，而是从 `case.json` 的 `output_contract` 动态读取并映射——平台契约变化时不会漏字段，也不会自证未做的检查。

# 好效果

**实际做过的验证**（本地自测，非平台分数）：
- 自建一幅 90×64 mm 的衰减振荡图，刻意给出偏小边距、0.18 pt 细线、希腊字母 μ/α、负号 Δ 和可选透明置信带。
- 在 Windows、Python 3.12、Matplotlib 3.10.7、PyMuPDF 1.26.5、Ghostscript 10.08.0 环境执行 **10 个本地用例**，均得到预期判定：
  - 通过 3 个 TIFF：300 dpi RGB/LZW、600 dpi 灰度/Deflate、300 dpi CMYK/LZW；
  - 通过 2 个 PDF：不允许透明且要求嵌入字体、保留矢量、最细 0.55 pt；另一份要求保留半透明色带；
  - 通过 2 个 EPS：要求嵌入字体、保留矢量、最细 0.45 pt，以及要求展平色带；两份都由 Ghostscript 渲染；目视复核了折线 EPS，标题、坐标、负号、希腊字母可见；
  - 3 个反例按预期报错：10 字节上限、源图仅 12×10 像素但要求 ≥300 dpi、未实现的配置字段。
- **契约映射验证**：给每个用例附加一个含 `output_contract` 的 `case.json`（含 `case_id`、`file_name`、`format`、`all_pass`、`preflight`、`evidence`、`dpi`、`width_mm`、`uncertainty` 及一个不可量测字段）。断言 `result.json` 含正确 `case_id`、全部可测字段被映射、不可量测字段进入 `_contract.missing` 且 `status=partial`——全部通过（10/10）。
- **对照基准**（`benchmarks/make_benchmark.py`，可复算）：同一图稿分别用「直接 `savefig` 的基础做法」与「本 Skill」导出，对比关键检查点（物理尺寸是否按规范、dpi/颜色/压缩是否实测回读、是否产出逐项 preflight、是否按契约填 result）。基础做法无 preflight、无实测回读、无法保证物理尺寸；本 Skill 均覆盖。此为自测对照，不是隐藏案例成绩。

**仍会失败或有限制**：复杂嵌套图元、混合色空间、特殊字体、满版背景和透明叠加可能需要人工复核；透明转换可能损失矢量；栅格成品不能直接证明原始字体与笔画属性；未声称通过外部排版软件兼容性测试或隐藏案例。这些限制如实写入 `result.json` 的 `uncertainty`。
