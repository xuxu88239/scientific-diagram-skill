---
name: source-bound-scientific-diagram
description: 依据固定科研材料生成或编辑可复用科研示意图（关系图、机制图、流程图）与数据图（柱/线/散点），产出分层可编辑 SVG、300dpi PNG、内嵌字体 PDF，并把每个实体、关系、数值、单位、图例项逐条绑定到来源证据。适用于科研示意图生成与编辑、机制图、通路图、流程图、editable_relationship_schematic、figure03、数据图重绘与图例映射；不用于统计计算、海报版式、艺术插画、封面设计，也不根据领域标签或常识补造基因名、浓度、时间点、单位或关系方向。
---

# 来源优先的科研示意图生成与编辑

## 何时使用与硬性边界

当输入包含 `case.json`、`task.md` 及科研材料（文字、数据表、PDF、已有图稿），并要求生成或编辑示意图、机制图、流程图或数据图时，执行本流程。只读实际材料，不根据文件名、领域标签、根元数据或常识猜科学内容。

- 图是科学论断，不是插画。机制图/关系图先做实体关系抽取，再布局画图；绝不先定布局再往框里塞名字。
- 图中每个实体、每条关系、每个数值与单位、每个图例项都必须回到来源材料的逐字短引。来源里没有的基因名、浓度、时间点、单位一律不出现。
- 关系方向以原文为准：「A 激活 B」画 A→B，绝不反向；「抑制」画 T 形终止符，不画箭头；「包含/组成」画嵌套，不画并列。
- 图例项、配色、标记形状与所依据数据表的分类逐项一致，数目一致；改动数据后必须重新渲染，图与数据同步。
- 同时交付可编辑源文件（SVG，文字可选、元素带稳定 ID）与导出件（PNG/PDF），并做导出合规检查。
- 无网络依赖；渲染只依赖运行环境声明的 scientific-python（matplotlib）。工作文件放 `/app/work`，最终产物放 `/app/output`。

## 调用步骤

### 1. 预检并建立诚实部分结果

```bash
python /skills/weekly-skill/scripts/prepare.py \
  --input-dir /input --skill-dir /skills/weekly-skill --work-dir /app/work --output-dir /app/output
```

脚本读取 `/input/case.json`、`/input/task.md` 和全部材料，记录原 `case_id` 与 `output_contract`，计算来源哈希，提取文字与证据块，写入 `/app/work/reading-manifest.json` 和 `/app/work/agent_answer.skeleton.json`，并立即落一份 `partial` 的 `/app/output/result.json`。不得为了让状态好看而跳过失败记录。缺材料、读不出文字、无来源都分别说明，不编造。

### 2. 阅读材料并抽取实体—关系清单

逐段读 `reading-manifest.json` 的正文与证据块。为每个打算画进图的元素找原文依据：

- 实体：准确名称（保留希腊字母、上下标）、类型、层级提示、证据短引。
- 关系：`subject --type--> object`，类型、方向、可选标注、证据短引。
- 包含：显式 `containment`，容器与成员都指回实体 ID。
- 数据图：把来源数据表的分类、数值、单位逐项转写进 `data`，不自行计算统计量。
- 图例：图例项与分类/系列逐项对应，颜色与形状一致。

只有能给出逐字短引的实体/关系才进入图。同名不等于同一实体；不同样品、条件、时间点、浓度始终分开。方向、限定词（可能、显著、与……相关、抑制 vs 激活）和归属（作者自述 vs 转述前人 vs 假设 vs 局限）如实保留。冲突不择一覆盖，写入 `conflicts` 并保留双方证据。

### 3. 按绘图语法填写 answer

按 `assets/answer.schema.json` 写 `/app/work/agent_answer.json`。字段模板与最小合成调用见 `references/minimal-example.md`；不得把示例当正式案例答案。

绘图语法与关系—视觉映射见 `references/drawing-grammar.md`。要点：

- 激活/上调/促进/导致 → 实线箭头指向被作用方；磷酸化箭头旁标 `P`，去磷酸化标 `−P`。
- 抑制/下调/阻断 → T 形终止符（横杠垂直压住连线末端），不画箭头。
- 结合/相互作用 → 无箭头线段或双向；转位 → 箭头并标 `translocates`。
- 包含/组成/是……的一部分 → 嵌套（容器大框内放成员），不是并列。
- 生成/转化 → 物质流箭头；时序/然后 → 箭头加序号；并列 → 同层并排不连线。
- 上游放左侧（水平流向）或上方（垂直流向），下游放右侧/下方。

关系 `type` 用规范词（决定视觉），原文动词写进 `label`。把来源动词归入：箭头类 `activation/stimulation/induction/promotion/increase/phosphorylation/translocation/production/recruitment/release/sequence/causal`；抑制类 `inhibition/downregulation/suppression/blockade/repression/decrease/knockdown`；结合/关联类 `binding/association/interaction/dimerization`；包含类 `contains/part_of`。拿不准方向或类型时，保留原文措辞写进 `label` 并把不确定写进 `uncertainty`，不擅自判定方向。

### 3b. 编辑已有图稿（source-preserving edit）

当 `task.md` 要求**修改**一张已有图稿（而非从零生成）时，先把它当来源材料读，再按「最小改动」重写完整 workorder，不要凭空重画：

1. `prepare` 已把输入里的 `.svg` 拆成 `<text>` 文字块与 `gid` 结构、`.pdf` 拆成逐页文字、`.docx/.pptx/.xlsx` 拆成文字/单元格；先读这些，确认现有图里的实体、关系、数值、图例和来源绑定。
2. 只改任务要求改的部分：改标签用 `relabel`、改关系方向用 `redirect`、加/删实体或关系用 `add_*`/`remove_*`、改数值或颜色用 `rescale`/`recolor`。
3. 每条改动都写进 `changes[]`：`target`、`action`、`from`、`to`、`reason`，并给 `evidence` 逐字短引；未改动的元素保留原 `evidence` 不重写。
4. 最终 `agent_answer.json` 是**编辑后的完整终态**（含未改动元素），不是只写改动项；`changes[]` 是「改了什么、为什么」的可核验记录。
5. `finalize` 会渲染终态并把 `changes[]` 原样写入 `change_log.json`，实现「图稿可复核 + 改动可追溯」的源保留编辑。

### 4. 渲染、QA 与交付

先做一次校验预检（不渲染，代价低），有硬错误就修正 answer 后重跑：

```bash
python /skills/weekly-skill/scripts/finalize.py check \
  --input-dir /input --answer /app/work/agent_answer.json \
  --skill-dir /skills/weekly-skill --work-dir /app/work
```

`check` 输出 `ok=false` 与具体 `errors`（缺实体/端点非法/证据不可溯源/数值不在来源/图例数目不符）。按错误定位修正 `agent_answer.json` 后再正式渲染：

```bash
python /skills/weekly-skill/scripts/finalize.py run \
  --input-dir /input --answer /app/work/agent_answer.json \
  --skill-dir /skills/weekly-skill --output-dir /app/output --work-dir /app/work
```

`finalize` 会做确定性校验与渲染，不是把 answer 复制到结果：

1. 校验 schema、实体/关系端点存在、证据短引能在来源中定位、图例与数据/分类一致、关系类型合法。
2. 按关系拓扑做分层布局（实体关系图）或按数据画图（数据图）。
3. 用 matplotlib 渲染：`figure.svg`（`svg.fonttype=none`，文字可选可编辑，元素带 `gid`）、`figure.png`（300 dpi）、`figure.pdf`（`pdf.fonttype=42`，内嵌 TrueType 字体）。
4. 写 `manifest.json`（元素→证据→来源）、`change_log.json`（编辑/生成改动）、`qa_report.json`、`figure-caption.md`。
5. 组合 `result.json`：原 `case_id`、真实状态、来源、不确定性、限制、全部产物路径及原 `output_contract` 每个字段。

任何校验失败都 `status=partial` 并保留已产出的部分文件定位问题；有真实冲突、未决关系或来源缺失时为 `partial` 或 `completed_with_review`。修复后重跑，不能手工把失败改成完成。

## 输出文件清单

| 文件 | 内容 |
|---|---|
| `figure.svg` | 可编辑矢量源文件：文字可选、元素带稳定 `gid`，含根级 `data-case-id`/`data-figure-type` 元数据 |
| `figure.png` | 300 dpi 位图预览，供目检遮挡、误连、层级与图例 |
| `figure.pdf` | 矢量导出件，内嵌字体，符合期刊投稿要求 |
| `figure-cmyk.pdf` | 可选：Ghostscript 可用时自动产出的打印 CMYK PDF（prepress、字体内嵌）；不可用时在 `qa_report.json` 记录原因 |
| `manifest.json` | 每个实体/关系/数值/图例项 → `source_id`、定位与逐字短引，可独立复核 |
| `change_log.json` | 生成或编辑的改动记录、输入与 answer 哈希 |
| `qa_report.json` | 结构、证据、图例—数据一致、导出检查结果 |
| `figure-caption.md` | 图题与图注草稿（标注单位、子图编号、图例） |
| `result.json` | 原 `case_id`、真实状态、全部产物、来源、不确定性、限制及原 `output_contract` 全字段 |

## 导出合规检查

渲染后自动检查并记入 `qa_report.json`：尺寸（mm）、PNG 分辨率（dpi≥300）、PDF 字体是否内嵌、SVG 是否含 `<text>`（文字可选）、色板是否全部为 sRGB 十六进制、图例项数与数据/分类数是否一致，并在 Ghostscript 可用时产出打印用 CMYK PDF。字体缺失、导出失败、色彩空间不符均记录原因与处置，不伪造通过。期刊/模板尺寸、CMYK、出血与线宽预设见 `references/export-presets.md`。

## 最小示例与验证

最小合成调用与示意输出见 `references/minimal-example.md`，不含组织方案例、白板或预制答案。开发验证覆盖成功生成、关系方向/抑制 T 形、包含嵌套、图例与数据一致、数据更新重绘、误差棒与分类轴、编辑（source-preserving）、缺证据/伪造标签拒绝、导出三件套与结果契约保留。方法与维护边界见 `references/method.md`；来源与借鉴边界见 `references/provenance.md`。
