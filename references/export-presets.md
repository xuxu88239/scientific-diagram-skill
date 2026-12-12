# 导出预设与合规检查

渲染器输出三件套：`figure.svg`（可编辑源）、`figure.png`（300 dpi 预览）、`figure.pdf`（矢量、内嵌字体）。以下预设可直接复用，也是 `qa_report.json` 的检查依据。

## 通用出图参数

| 项 | 取值 | 说明 |
|---|---|---|
| SVG 文字 | `svg.fonttype=none` | 文字为可选 `<text>`，字体名保留、可替换 |
| PDF 字体 | `pdf.fonttype=42` | TrueType 内嵌，复制/检索不丢字 |
| PNG 分辨率 | 300 dpi | 位图预览满足期刊最低要求 |
| 色板 | 全部 sRGB 十六进制 `#rrggbb` | 不混用命名色/CMYK 值，保证色彩空间一致 |
| 线条 | 主图 1.3–1.6 pt，轴线 0.6–1.0 pt，网格 0.4 pt | 小尺寸印刷仍可辨 |

## 期刊/模板对照（示例预设，需按目标期刊最终确认）

| 场景 | 尺寸 | 分辨率 | 备注 |
|---|---|---|---|
| 单栏图（Nature 系正文） | 88 mm 宽 | ≥300 dpi | 正文字号 ≥5 pt |
| 双栏图（Cell/Science） | 180 mm 宽 | ≥300 dpi | 最大字 7–9 pt |
| 答辩/基金本子 | A4 内 150–170 mm 宽 | ≥300 dpi | 预留 1.5–2 cm 边距 |
| 海报 | 按版面放大 | 150–300 dpi | 矢量优先，位图按 1:1 |

## 自动检查项（写入 `qa_report.json`）

- `svg_text_selectable`：SVG 含 `<text>`，文字可选中。
- `png_dpi`：300。
- `pdf_font_embedded`：TrueType 内嵌。
- `color_space`：所有填充/描边为 sRGB 十六进制，无未定义命名色。
- `cmyk_pdf`：`figure-cmyk.pdf`（打印 CMYK）是否已生成；`cmyk_detail` 记录转换方式或未生成原因。
- `legend_consistency`：图例项数与数据系列/关系种类数一致。
- `dimensions`：SVG 画布宽高（pt），换算 mm 供投稿核对。

字体缺失、导出失败、色彩空间不符、图例不一致都记入 `errors/warnings`，不伪造通过。

## RGB → CMYK 打印预设

屏幕/预览用 sRGB（`figure.svg/png/pdf` 默认 RGB）；印刷终稿按目标期刊要求转 CMYK。`finalize` 会在 Ghostscript 可用时自动产出 `figure-cmyk.pdf`（prepress、字体内嵌、DeviceCMYK）。Ghostscript 不可用时记入 `warnings.cmyk_not_applied`，可手动执行：

```bash
gs -dSAFER -dBATCH -dNOPAUSE -sDEVICE=pdfwrite \
   -dColorConversionStrategy=CMYK -dProcessColorModel=/DeviceCMYK \
   -dPDFSETTINGS=/prepress -dEmbedAllFonts=true \
   -sOutputFile=figure-cmyk.pdf figure.pdf
```

CMYK 目标色值（如纯黑 K、纯白、专色）取决于目标期刊/印刷厂 ICC 与专色定义，属人工交付前确认项，不在 Skill 自动改写范围内；Skill 只保证「sRGB 内部一致 + 可一键转 CMYK」而不替用户选定出版色空间。

## 出血与安全边距

- 满版出血图：画布每边加 3 mm 出血，关键内容（文字、线条）离裁切边 ≥ 5 mm。
- 非出血图：按目标版心尺寸等比缩放，字号 ≥ 5 pt（单栏）或 ≥ 6 pt（双栏）。
- 线宽最小 0.5 pt（印刷）／0.25 pt（仅屏幕）；网格线、辅助线按最低可见线宽。
