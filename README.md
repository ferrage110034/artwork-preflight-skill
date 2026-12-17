# journal-artwork-preflight

按技术规范导出科研图稿（TIFF/PDF/EPS），对实际生成的文件逐项检查属性与画面完整性，并按 `case.json` 的 `output_contract` 交付 `result.json`。

## 快速开始

```sh
python -B export_artwork.py <要求.json> <作图脚本.py> <输出目录> [/input/case.json]
```

- `<要求.json>`：技术要求配置，含 `file_name`、`format`、物理尺寸、分辨率、颜色模式、压缩、字体、线宽、文件大小限制等；
- `<作图脚本.py>`：提供无参 `make_figure()`（返回 Matplotlib Figure）的 Python 脚本；
- `<输出目录>`：成品与报告写入目录（每次用空目录）；
- `[/input/case.json]`：可选，平台案例文件，含 `case_id` 与 `output_contract`；省略时自动查找。

## 输出

| 文件 | 说明 |
|---|---|
| `<输出目录>/<file_name>` | 按规范导出的成品 |
| `<输出目录>/preflight.json` | 逐项 `required/measured/pass` + `all_pass` 汇总 + `evidence`（SHA-256、像素、字体、矢量等） |
| `<输出目录>/result.json` | 含 `case_id`，覆盖 `output_contract` 全部字段；`_contract` 记录映射/缺项 |

## 环境依赖

- Python 3.10+
- Matplotlib 3.7+、NumPy
- Pillow（含 libtiff，TIFF 回读）
- PyMuPDF（PDF/EPS 取证，推荐 1.26.x）
- Ghostscript（`gs`/`gswin64c`，EPS 与颜色/透明转换）

```sh
python -c "import matplotlib,numpy,PIL,fitz"
gs --version
```

## 输入字段字典

| 字段 | 含义 | 备注 |
|---|---|---|
| `file_name` | 目标文件名（含扩展名） | 单个文件，不带目录 |
| `format` | TIFF / PDF / EPS | 与扩展名一致 |
| `width_mm`,`height_mm` | 物理宽高 | 支持 `_cm`/`_in`/`_pt`；缺高度按比例 |
| `dpi` | 分辨率 | TIFF 直接绘制像素；`min_dpi` 为下界 |
| `color_mode` | RGB / CMYK / Grayscale | |
| `compression` | LZW / deflate / none / packbits | 仅 TIFF |
| `embed_fonts` | 是否嵌入字体 | 矢量格式 |
| `preserve_vector` | 是否保留矢量 | 矢量格式 |
| `min_line_width_pt` | 最小线宽 | pt |
| `min_font_size_pt` | 最小字号 | pt |
| `allow_transparency` | 是否允许透明 | EPS 不支持原生半透明 |
| `max_file_size_mb`/`_kb`/`_bytes` | 文件大小上限 | |
| `tolerance_mm` | 尺寸容差 | 默认半像素 / 矢量 0.02 mm |

## 输出契约

`result.json` 从 `case.json` 的 `output_contract` **动态**取字段并映射。无法从成品量测的字段写 `null` 并记入 `_contract.missing`，`status` 降为 `partial`。平台契约变化无需改代码。

## 自测

```sh
python tests/run_tests.py        # 10 个用例（3 TIFF、2 PDF、2 EPS、3 反例）+ 契约映射断言
python benchmarks/make_benchmark.py   # 基础做法 vs 本 Skill 的可复算对照
```

## 限制

- 自动检查是启发式，不替代目视复核；复杂图元、混色、特殊字体、满版、透明叠加需人工看。
- 透明转换可能损失矢量；栅格成品不能证明原始字体/笔画属性。
- 未在外部排版软件中运行测试，不声明其兼容性。

详见 `references/RULES.md`。
