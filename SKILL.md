---
name: journal-artwork-preflight
description: 从可信 Python make_figure() 与 JSON 技术规范导出科研图稿，用实际 TIFF、PDF 或 EPS 检查尺寸、DPI、色彩、压缩、字体、矢量与画面完整性，逐项生成 required/measured/pass 的 preflight.json，并按 case.json 的 output_contract 动态填写 result.json。用于科研图稿交稿前的规范导出与文件检查。
---

# 科研图稿 · 规范导出与文件检查

把「读技术要求 → 调用 make_figure() → 导出 TIFF/PDF/EPS → 对成品实测 → 按契约交付」串成可复核的链。**先读 `/input/case.json`、`task.md` 和作图脚本，再实际运行脚本，不要把示例数字当正式答案。**

## 1. 建立边界（必须）

1. 读 `/input/case.json`、同目录 `task.md`、`environment/resources.yaml`（若有）。把 `output_contract` 逐字段抄成待验表：字段名、类型、是否必填、单位、文件名/路径、状态枚举、尺寸/分辨率/颜色/压缩/字体/线宽/文件大小等约束；**记录 `case_id` 原文**。
2. 把技术规范 JSON 与 `task.md` 的要求对齐；两者冲突时以 `case.json` 为准，并把冲突写进报告的 `uncertainty`。
3. 只运行可信输入：作图脚本会执行 Python。确认 `make_figure()` 无参数且只返回一个 Matplotlib Figure；文件相对引用从脚本所在目录解析。
4. 中间文件放 `/app/work`，最终文件放 `/app/output`。每次用**空的独立输出目录**，不能拿上次的文件验收。不写账号、密码、令牌或 API Key。

## 2. 环境

Python 3.10+、Matplotlib 3.7+、NumPy、Pillow（含 libtiff）；PDF/EPS 需要 PyMuPDF（推荐 1.26.x）；EPS、矢量转灰度/CMYK 或 PDF 透明展平还需系统 Ghostscript（`gs` 或 `gswin64c`），以及源图所用字体。先 `python -c "import matplotlib,numpy,PIL,fitz"`、`gs --version` 确认。仅在获准环境补依赖，不虚报未运行的检查。

## 3. 运行

```sh
python -B export_artwork.py /case/spec.json /case/plot.py /case/out [/input/case.json]
```

- 前三个参数是运行规范：`<要求.json> <作图脚本.py> <输出目录>`。
- 第 4 个可选参数指向 `case.json`；省略时脚本按约定自动查找（`/input/case.json`、requirements 同目录的 `case.json`、requirements 文件内嵌的 `output_contract`）。

预期 `out/` 只有配置的 `file_name`、`preflight.json`、`result.json`。退出 0 表示自动项全通过，退出 1 时先读失败字段，不把失败包装为成功。

## 4. 输入适配

示例结构（不是固定案例）：`{"file_name":"panel.pdf","format":"PDF","width_mm":85,"height_mm":60,"embed_fonts":true,"preserve_vector":true,"min_line_width_pt":0.5,"allow_transparency":false,"max_file_size_mb":5}`。

- 文件名只接受单个文件，不带目录。格式 TIFF/TIF、PDF、EPS。尺寸默认 mm，支持 `_cm`/`_in`/`_pt` 后缀或 `size_mm` 对象；未指定高度按原比例；**禁止用 tight 裁边代替指定物理尺寸**。TIFF 从目标物理尺寸按 `dpi` 直接绘制到最近整像素（默认 300）；`min_dpi` 为下界。
- `color_mode`：RGB / CMYK / Grayscale。TIFF `compression`：LZW / deflate / none / packbits；透明背景用 RGBA + `transparent: true`。EPS 不支持原生半透明，转换可能栅格化，需再看矢量与字体检查。
- 矢量页可用 `embed_fonts`、`preserve_vector`、`allow_type3`、`min_line_width_pt`、`min_font_size_pt`、`font_family`。`dpi` 对纯矢量页无全页意义，按嵌入图像最低有效分辨率检查（纯矢量记为不适用）。`min_image_dpi` 用源图数组与呈现尺寸估算，不把重采样/改标签当作恢复细节。
- 先逐项对照 `normalize` 与 `score`。未识别字段默认失败。若评测使用不同字段/嵌套/单位，保留原件，按语义映射后重跑，报告用任务指定键与结构。不自证未做的检查。

## 5. 验收与修复

1. `preflight.json` 的 `checks` 每项含 `required/measured/pass`，`all_pass` 等于所有布尔结果的合取；`evidence` 含成品 SHA-256、字节数、像素边界与各格式证据。TIFF 查双轴分辨率标签、分辨率单位、像素矩阵、颜色通道与压缩号；PDF 读实际页面、绘制路径、字体程序、透明资源及图像变换；EPS 查 DSC 框与字体资源、用 Ghostscript 渲染并在回放 PDF 上测量。
2. **必须目视复核**：TIFF 用 Pillow 打开，PDF 用 PyMuPDF `get_pixmap()` 渲染，EPS 用 `gs -dSAFER -dBATCH -dNOPAUSE -dEPSCrop -sDEVICE=png16m -r180 -sOutputFile=review.png input.eps`，预览放输出目录之外。对照源图检查四边、面板编号、图例、标尺、上下标、负号、希腊字母、中文、误差棒、遮挡、透明色带与像素图。自动边缘接触检查是启发式，不是完整性证明。
3. 边缘溢出先收紧子图间距、移动轴/图例，不靠增大成品尺寸解围；缺字换涵盖相应 Unicode 的授权字体；细线检查 spine/tick/集合/图例；体积超标先优化无损压缩，不降到要求以下；透明展平损失矢量时，优先在已知单色背景且不与其他内容叠加处局部合成，保留字体与曲线。修改后重新调用入口、回读新文件并核对散列。

## 6. 按 output_contract 交付 result.json

- 脚本从 `case.json` 的 `output_contract` **动态**取字段清单，逐字段从实测上下文映射值（`case_id`、`status`、`file_name`、`format`、`preflight`、`evidence`、`dpi`、`width_mm`、`sources`、`uncertainty` 等）。`result.json` 里的 `_contract` 记录 `mapped` 与 `missing`，便于复核。
- 无法从成品量测的字段不编造：留 `null` 并记入 `_contract.missing`，`status` 降为 `partial` 并在 `uncertainty` 说明。
- 若平台给出统一的 result 模板，以模板为准：从实际文件填入必填键，不得修改实测值，不把内部调试文件放进产物目录。
- 平台契约变化时无需改代码：脚本按 `case.json` 的字段名自动映射；未知字段回退为 `null` 并如实标注，绝不硬编码字段清单自证 `all_pass`。

## 7. 资源

- `README.md`：用户向说明、字段字典、环境依赖、调用示例与限制。
- `references/RULES.md`：格式/单位/容差/判据的技术规则与证据来源。
- `tests/run_tests.py`：10 个本地用例（3 TIFF、2 PDF、2 EPS、3 反例）的自测脚本，含契约映射断言。
- `benchmarks/make_benchmark.py`：可复算的对照基准，记录「本 Skill vs 直接 savefig 的基础做法」在关键检查点上的差异。
