# RULES.md — 格式 / 单位 / 容差 / 判据

本文件说明 `export_artwork.py` 与 `inspect_art.py` 采用的判据与证据来源，供他人复核与扩展。

## 单位与尺寸

- 尺寸默认 mm。`width_cm`/`width_in`/`width_pt` 等按 1 cm = 10 mm、1 in = 25.4 mm、1 pt = 25.4/72 mm 换算。
- 未给出高度时按原图宽高比推算；`size_mm`/`dimensions` 对象内的 `width/height` 等价处理。
- TIFF 按 `width_mm × dpi / 25.4` 计算目标像素并取整；物理尺寸由此反算，容差默认半像素且至少 0.01 mm。
- 矢量（PDF/EPS）尺寸来自页面/边界框，默认容差 0.02 mm；案例指定 `tolerance_mm` 时以其为准。
- **禁止**用 `bbox_inches='tight'` 之类裁边替代指定物理尺寸；边缘溢出应通过调整轴位/边距解决。

## 分辨率

- TIFF：从双轴分辨率标签（TIFF tag 282/283）与分辨率单位（tag 296）读出 `dpi_x/dpi_y`；`dpi` 必须精确匹配（±0.01），`min_dpi` 为下界。
- 纯矢量页 `dpi` 无全页意义，记为不适用（null）；若含内嵌位图，按位图最低有效分辨率检查。
- `min_image_dpi`：用源图数组尺寸与呈现尺寸估算下界；重采样或改标签不算恢复细节。

## 颜色模式

- TIFF 从解码后的 `Image.mode` 判定（RGB/RGBA/L/CMYK）。
- PDF 从内容流的 `rg/RG/k/K/g/G` 操作符与内嵌图像色彩空间汇总；单色标量空间记为 Grayscale，多通道为 RGB/CMYK，混合记为 mixed。
- CMYK 转换用 Ghostscript `-sColorConversionStrategy`；不宣称设备色转换是 ICC 打样。

## 压缩

- TIFF 压缩号：1=none, 5=lzw, 7=jpeg, 8/32946=deflate, 32773=packbits。
- 要求压缩时按压缩号映射判定；未要求不检查。

## 字体与矢量

- PDF：遍历页面字体（`get_fonts`），用 `extract_font` 判断是否嵌入；`embed_fonts` 要求全部字体嵌入。
- 最小字号来自 `get_texttrace()` 的字符尺寸；最小线宽来自 `get_drawings()` 的描边宽度。
- EPS：解析 `/FontType N def` 与 Type 42 `/sfnts` 字体程序，判定嵌入；`preserve_vector` 要求存在绘制路径或文字。
- `allow_type3` 拒绝 Type 3 字体。

## 画面完整性

- 渲染像素（`render_px`）与墨迹边界（`ink_bbox_px`）由 `pixels()` 计算：以四角背景色为基准做差分，得非空判定 `nonblank` 与边缘接触 `edge_contact`。
- `layout_overflow`：绘制后检查轴/文字是否越出画布（源侧诊断，非成品测量）。
- 自动边缘/非空判定是启发式；**必须**渲染后目视复核四边、编号、图例、上下标、负号、希腊字母、中文、误差棒等。

## 契约映射

- `find_case()` 按序查找 `case.json`：显式参数 / 环境变量 `ARTWORK_CASE`、`CASE_JSON` / `/input/case.json` / requirements 同目录或父目录 / requirements 内嵌 `output_contract`。
- `contract_spec()` 接受 `output_contract` 为字典 `{name: spec}`、列表、或 `required_fields`/`required` 子结构。
- `contract_value()` 按字段名语义映射到实测值；未识别字段回退 `null` 并记入 `_contract.missing`，`status` 降为 `partial`。
- **不自证**：绝不把未实测的字段写为通过或编造值。

## 证据来源

所有 `measured` 值均来自对真实成品文件的读取（`inspect_art.py`），`evidence` 记录 SHA-256、字节数、像素边界与各格式证据。未在外部软件中运行测试的，不声称兼容。
