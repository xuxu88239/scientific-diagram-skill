# 方法、契约与维护说明

## 1. 职责分工

脚本负责可重复部分：输入盘点、文字与证据块抽取、来源哈希、工作底稿骨架、实体关系分层布局、SVG/PNG/PDF 渲染、图例—数据一致校验、证据回查、来源清单、变更记录、QA 与结果组合。

Agent 负责需要科学阅读的部分：判断实体类型与层级、关系类型与方向、包含关系、图例与数据映射、逐字短引、归属与限定词、冲突是否真实存在。

因此 `agent_answer.json` 不是可选装饰，也不是正式答案资源；它是每次运行根据实际材料新生成的工作底稿。程序不会用语义常识自动补实体，不会把词面共现自动升级为因果，不会把抑制画成激活。

## 2. 输入与来源规则

固定输入：`/input/case.json`、`/input/task.md` 及材料文件。

- `case.json` 提供 `case_id` 与 `output_contract`；两者原样保留，不根据领域标签补造。
- 材料按相对路径排序得到稳定 `source_id`（`src-01`、`src-02`……）。文本类文件抽取段落块，PDF 经 `pdftotext -layout` 按页抽取，docx/xlsx/pptx 用标准库 zipfile+XML 抽取正文/单元格/幻灯片文本；`.svg` 抽取 `<text>` 文字块与 `gid` 结构（编辑任务的现况依据）；栅格图片（png/jpg/tif）优先经 `tesseract`（eng+chi_sim，退 eng）、其次 `pytesseract` 做 OCR 成文字块，OCR 不可用才登记哈希并如实说明无文字层。
- 每个证据块带 `source_id` 与 `locator`（行号 L# 或 page #）。Agent 的 `quote` 尽量为来源原文逐字子串；finalize 回查时，`quote` 未逐字命中但实体/关系标签可在来源定位（希腊字母自动归一）则降为警告，标签也找不到才报 `evidence_not_found`。
- 输入文件与 answer 均计算 SHA-256，写入变更记录。

## 3. 布局算法

- 关系图：以关系为有向边做拓扑分层（Kahn 算法），无入边实体在流起点；用重心法对相邻列排序减少连线交叉。连线采用边到边的直连（水平或垂直取主轴向），不做弧线/绕行，保证任意拓扑下不会产生额外重叠或绕行歧义；包含关系把成员纳入容器大框，容器只画虚线框 + 顶部标签，不重复填充。
- 布局 QA：渲染后以直连线段近似做几何检测，统计边—边交叉与边—盒交叉并写入 `qa_report.layout_issues`（只报告、不阻断、不改画法），供独立复核图面规范。
- 数据图：`bar_chart`（含分组柱、水平柱、误差棒、分类 x 值、对数轴）、`line_chart`、`scatter` 由 matplotlib 原生轴绘制，系列颜色与图例一致。
- 几何只计算一次（数据单位），SVG/PNG/PDF 共享同一场景，保证三件一致。

## 4. 输出契约处理

`result.json` 保留原 `output_contract` 的每个字段。字段按名称/类型映射到产物：`svg/png/pdf`、`manifest/source_trace/provenance`、`change_log/version`、`qa_report/audit`、`caption/legend`、`figure/schematic/diagram/editable`、`export/preview`，以及 `status/sources/uncertainty/case_id`。未识别的专用字段置 `null` 并在 coverage 中标明，不虚构内容。

## 5. 状态

- `completed`：无错误、无冲突、无未决不确定性。
- `completed_with_review`：无错误，但存在真实冲突或不确定性。
- `partial`：已产出图但存在证据未回查、端点非法、无实体、渲染异常等错误。
- `failure`：无法产出图（缺 case、缺 answer、answer 非法、渲染彻底失败）。

失败产物仍保留以定位问题；修复后重跑，不手工改状态。

## 6. 限制与维护

- 只支持来源已提供的文字、表格与可提取 PDF 文字层；栅格图经 OCR 提取文字，OCR 不可用或图内无文字时不编造，如实降级。
- 不负责统计计算、海报版式、艺术插画与图像美化；印刷终稿的 CMYK 由 Ghostscript 预设可一键转换，专色/ICC 由人工按目标期刊确认。
- SVG/PNG/PDF 是程序真实生成的预览与源文件，不是预制答案。
- 维护时修改 `VERSION`、schema、SKILL 与方法说明；运行全部 unittest、合成示例和 preflight。日志只记录真实执行结果，不写基准分数，不把合成示例当正式案例表现。
