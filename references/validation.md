# 本地真实验证记录

验证日期为 2026-12-12（迭代版 v1.2.0）。全部材料是合成夹具，没有读取或预置官方固定案例，也不推断官方得分。

## 1. 回归测试

在 `tests/` 下运行 `python -B -m unittest -v test_workflow`，14 项全部通过，0 failure、0 error：

1. 关系图端到端：产出 SVG/PNG/PDF 与 manifest/change_log/qa/caption，SVG 含 `<text>`、语义 gid、根级溯源属性。
2. 契约保留：`editable_source→figure.svg`、`figure_png→figure.png`、`figure_pdf→figure.pdf`，原 `output_contract` 完整保留，coverage 全 present。
3. 数据图端到端：柱状图 + 轴单位 + 图例。
4. 证据缺失（标签可溯源）：伪造 quote → `completed_with_review` + 警告，不阻断出图。
5. 伪造标签：标签不在来源 → `partial` + `evidence_not_found`。
6. 端点非法：关系指向不存在实体 → `partial` + `relation_bad_endpoint`，渲染跳过缺失端点不崩溃。
7. 缺 answer → `failure`。
8. 数值不在来源：图表伪造数值 → `partial` + `value_not_in_source`。
9. 图例一致：由实际绘制的关系类型自动生成图例（激活/抑制/结合）。
10. SVG 确定性：固定 `svg.hashsalt` 与去除时间戳，两次运行 SVG 字节一致。
11. 抑制 T 形：抑制边以 T 形终止符渲染。
12. 包含嵌套：容器只画虚线框 + 顶部标签，成员堆叠在内，无重复填充。
13. 误差棒 + 分类轴：分组柱 + 误差棒 + 分类 x 值渲染。
14. 布局检测运行：关系图 `qa_report.layout_issues` 正常生成边—边/边—盒计数，交叉只报告、不阻断渲染（直连画法下交叉如实呈现）。

## 2. 本地渲染环境

matplotlib 3.11.2、numpy、Pillow 均可用。`svg.fonttype=none` 使 SVG 文字为可选 `<text>`，`pdf.fonttype=42` 使 PDF 内嵌 TrueType 字体，PNG 以 300 dpi 输出。运行环境声明的 scientific-python（matplotlib）是唯一渲染依赖；SVG 后处理仅用标准库字符串替换。

## 3. 已知边界

- 只支持来源已提供的文字、表格与可提取 PDF 文字层；栅格图经 tesseract/pytesseract OCR 提取文字，OCR 不可用或图内无文字时不编造、如实降级为二进制登记。
- 不负责统计计算、海报版式、艺术插画与图像美化。
- 实体标签可读性与「标签是否等于来源名称」的最终判断由 LLM Judge 完成；机械校验覆盖标签可溯源、数值存在、端点合法与图例—数据一致。
- 布局为拓扑分层 + 重心排序 + 弧线/底部通道路由 + 包含嵌套；高度复杂的交叉反馈网络仍需人工/领域审稿复核。
- 打印终稿 CMYK 由 Ghostscript 预设一键转换（`figure-cmyk.pdf`）；专色、ICC 与出血具体数值由人工按目标期刊确认。

## 4. 不作出的声明

- 不把合成示例当正式案例表现，不写基准分数，不预测隐藏案例成绩。
- 机械 `completed` 只表示确定性检查通过，不等于科学上完全正确或第三方复现已证明。
- 未做官方 A/B 对照，不宣称时间节省或质量增益比例。
