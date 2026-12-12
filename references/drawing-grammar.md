# 绘图语法：实体、关系与图面规范

本文件是 Agent 抽取与渲染之间的约定。目标是让「结构画对」先于「画得好看」。

## 1. 实体类型与默认图形

| 实体 type | 默认 shape | 典型对象 |
|---|---|---|
| `protein` | roundbox 圆角矩形 | 蛋白、激酶、受体、转录因子 |
| `gene` | ellipse 椭圆 | 基因名（可斜体） |
| `complex` | roundbox 圆角矩形（较大） | 复合物、多亚基结构 |
| `pathway` / `process` | roundbox 圆角矩形 | 通路、信号级联、代谢过程 |
| `drug` | hexagon 六边形 | 抑制剂、激动剂、药物 |
| `phenotype` | ellipse 椭圆 | 表型、结局、疾病状态 |
| `cell` / `tissue` | circle/ellipse 圆/椭圆 | 细胞、组织、区室 |
| `molecule` | circle 小圆 | 小分子、代谢物、离子 |
| `sample` / `condition` | box 矩形 | 样本、条件、分组 |
| `other` | box 矩形 | 未归类的实体 |

实体名称必须与来源一致，保留希腊字母、上下标和修饰（如 `p-AKT`、`TNF-α`、`IL-6`）。来源没有的名称不得出现；不确定拼写或别名时用来源原文，并可在 `note` 说明。

## 2. 关系类型与视觉映射（方向铁律）

关系的阅读方向是 `subject --type--> object`。视觉符号必须与科学含义一致：

**`type` 决定视觉，原文动词写进 `label`。** 三类视觉 + 嵌套：

| 视觉类 | 符号 | 常见 `type` 取值（含来源动词的规范化） |
|---|---|---|
| 箭头（激活/促进/正向） | 实线箭头 → | `activation` `stimulation` `induction` `promotion` `increase` `enhancement` `upregulation` `phosphorylation` `dephosphorylation` `translocation` `production` `generation` `secretion` `conversion` `recruitment` `release` `catalysis` `mediation` `sequence` `causal` |
| T 形（抑制/负向） | 实线 T 形终止 ⊣ | `inhibition` `downregulation` `suppression` `blockade` `repression` `decrease` `prevention` `inactivation` `knockdown` `silencing` `antagonism` |
| 虚线（结合/关联，无方向） | 虚线无箭头 | `binding` `association` `interaction` `dimerization` `colocalization` `correlation` |
| 嵌套（包含/组成） | 容器大框 | 用 `containment` 表达，不用箭头、不画并列 |

磷酸化/去磷酸化在箭头旁标注 `P`/`−P`，转位标注 `translocates`，时序标注序号；这些都是 `label`，不改 `type`。拿不准方向时保留原文措辞写进 `label`，把不确定写进 `uncertainty`，不擅自判定方向。

常见错误（必须避免）：

- 抑制画成箭头（会把「阻断」误读为「激活」）。
- 上下游颠倒：把「X 激活 Y」画成 Y→X。
- 包含关系画成并列：把「复合物含 A、B」画成 A 与 B 并排。
- 把共现/相关当成因果：只有原文明确因果时才用 `causal`。
- 把「作者假设」当「已验证」：假设关系仍可画，但要在 `uncertainty` 或 `note` 标注为假设/预期。

## 3. 层级与布局

- 主流向由 `orientation` 决定；默认 `auto` 由关系拓扑自动分层：无入边的实体在左（或上），下游向右（或下）。
- `group` 字段提示层级：`input`/`upstream` 在流起点，`core` 居中，`downstream`/`output` 在流终点，`control` 为对照或调控旁支。
- 包含：`containment` 把成员放进容器大框，容器框自动包住成员；成员不再与容器并列连线。
- 并列：同层实体并排，不加连线。
- 渲染器负责留白、对齐、字号层级；连线为边到边直连（主轴向），避免复杂绕行带来的额外歧义，渲染后统计边—边/边—盒交叉写入 `qa_report.layout_issues`（仅报告）。若特定实体必须固定位置，可在 `entities[].note` 说明，但坐标由渲染器计算。

## 4. 证据纪律

- 每个实体、每条关系、每个数值/单位、每个图例项都有 `evidence`，含 `source_id`、`locator`（行号/段落/页码/单元格）与逐字 `quote`。
- `quote` 尽量是来源原文的逐字子串（仅 NFKC 与空白归一）。finalize 回查时：`quote` 找到 → 通过；`quote` 未逐字命中但**实体/关系两端的标签**能在来源中定位（希腊字母自动归一，`TNF-α` ≡ `TNF-alpha`）→ 降为警告 `evidence_quote_not_verbatim`，不阻断出图；标签也找不到 → 才报 `evidence_not_found` 并降 `partial`。科学上是否画对最终由 LLM Judge 判定，机械校验只负责可追溯性。
- 来源中的限定词（可能、显著、在……条件下、与……相关）与归属（作者自述/转述前人/假设/局限）要保留；不因「画图方便」而丢弃。
- 冲突不择一覆盖：同一关系若来源矛盾，写入 `conflicts` 并保留双方证据。

## 5. 图例与数据映射

- 数据图的图例项必须与 `data.series` 的系列逐项对应，数目一致；每个系列一个颜色，颜色在图中与图例中一致。
- 坐标轴标签与单位来自来源（`data.x.unit`、`data.y.unit`）；来源没有单位则留空，不补造。
- 数值逐项从来源数据表转写，不做统计计算（本题不负责统计方法）。改动数据后重新渲染，图自动同步。
- 支持：多系列分组柱、误差棒（系列级 `series.error` 或点级 `points[].error/error_lo/error_hi`）、分类 x 值（`data.x.values`）、对数轴（`data.x/y.scale=log`）、水平方向（`data.orientation=horizontal`）。

## 6. 导出规范

渲染器固定输出三件套并在 `qa_report.json` 记录检查结果：

- `figure.svg`：可编辑矢量，文字为 `<text>`（可选可编辑），元素带语义 `gid`。
- `figure.png`：300 dpi 位图预览。
- `figure.pdf`：矢量、字体内嵌（TrueType）。

检查项：尺寸（mm）、PNG≥300 dpi、PDF 字体内嵌、SVG 含 `<text>`、色板为 sRGB 十六进制、图例项数与数据/分类一致。期刊/模板预设与线宽、色彩空间要求见 `references/export-presets.md`。
