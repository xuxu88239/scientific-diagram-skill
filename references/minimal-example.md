# 最小调用示例（合成，非正式案例）

以下示例仅用于说明接口与完整流程，不包含组织方案例、白板或预制答案。示意输出在开发期实际运行产生，明确标注为示例。

## 输入

`input/case.json`（含 `case_id` 与 `output_contract`）、`input/task.md`、`input/source-bio.txt`：

```
TNF-alpha binds to the TNF receptor TNFR1.

TNFR1 activation recruits TRADD.

TRADD activates the IKK complex.
...
BAY 11-7082 inhibits phosphorylation of IkappaB-alpha by the IKK complex.
```

## Agent 工作底稿（节选）

Agent 阅读材料后填写 `agent_answer.json`，每个实体/关系带逐字短引：

```json
{
  "case_id": "synth-bio-01",
  "figure_type": "relationship_schematic",
  "title": "TNF signaling cascade",
  "entities": [
    {"id": "g1", "label": "TNF-α", "type": "molecule", "group": "input",
     "evidence": [{"source_id": "src-01", "locator": "L1",
                   "quote": "TNF-alpha binds to the TNF receptor TNFR1"}]}
  ],
  "relations": [
    {"id": "e1", "subject": "g1", "object": "g2", "type": "binding",
     "evidence": [{"source_id": "src-01", "locator": "L1",
                   "quote": "TNF-alpha binds to the TNF receptor TNFR1"}]}
  ]
}
```

## 调用

```bash
python /skills/weekly-skill/scripts/prepare.py \
  --input-dir /input --skill-dir /skills/weekly-skill \
  --work-dir /app/work --output-dir /app/output

# Agent 阅读 /app/work/reading-manifest.json，填写 /app/work/agent_answer.json

python /skills/weekly-skill/scripts/finalize.py run \
  --input-dir /input --answer /app/work/agent_answer.json \
  --skill-dir /skills/weekly-skill --output-dir /app/output --work-dir /app/work
```

## 示意输出

- `figure.svg`：可编辑矢量，`<text>` 文字可选，`id="entity:g1"`、`id="relation:e1"` 等语义 gid，根级 `data-case-id`/`data-figure-type`。
- `figure.png`：300 dpi 预览（目检可看到激活箭头、抑制 T 形、结合虚线、六边形药物与椭圆基因）。
- `figure.pdf`：矢量、字体内嵌。
- `manifest.json`：每个实体/关系/图例项 → `source_id`、`locator` 与逐字短引。
- `result.json`：`status=completed`，保留原 `output_contract` 每个字段。

数据图同理：`figure_type` 取 `bar_chart/line_chart/scatter`，数值与图例从 `data.series` 转写并回查来源，改动数据后重跑即同步更新。
