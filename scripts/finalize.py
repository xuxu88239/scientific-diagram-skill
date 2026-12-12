#!/usr/bin/env python3
"""finalize.py — orchestrate validation, rendering and result composition.

Preserves every field of the original output_contract from case.json, mapping
the figure deliverables onto contract fields by name/type, and reports an
honest status. Never fabricates missing software state or scientific data.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render  # noqa: E402

VERSION = "1.1.0"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def contract_fields(output_contract):
    """Return ordered list of (field, declared_type)."""
    if not isinstance(output_contract, dict):
        return []
    props = output_contract.get("properties")
    if isinstance(props, dict):
        out = []
        for k, v in props.items():
            t = v.get("type") if isinstance(v, dict) else None
            out.append((k, t))
        return out
    # field -> type map form
    out = []
    for k, v in output_contract.items():
        if k in ("properties", "required", "type", "title", "description"):
            continue
        out.append((k, v if isinstance(v, str) else None))
    return out


ARTIFACT_KEYS = {
    "editable_source": "figure.svg",
    "svg": "figure.svg",
    "png": "figure.png",
    "pdf": "figure.pdf",
    "manifest": "manifest.json",
    "source_trace": "manifest.json",
    "change_log": "change_log.json",
    "qa_report": "qa_report.json",
    "caption": "figure-caption.md",
}


def map_contract_field(field: str, artifacts: dict, status: str,
                       sources: list, uncertainty: list) -> dict:
    f = field.lower()
    value = None
    mapped_from = None
    if f == "status":
        value, mapped_from = status, "status"
    elif f == "sources":
        value, mapped_from = sources, "sources"
    elif f == "uncertainty":
        value, mapped_from = uncertainty, "uncertainty"
    elif f == "case_id":
        value, mapped_from = artifacts.get("case_id"), "case_id"
    elif "svg" in f:
        value, mapped_from = artifacts.get("svg"), "figure.svg"
    elif "png" in f:
        value, mapped_from = artifacts.get("png"), "figure.png"
    elif "pdf" in f:
        value, mapped_from = artifacts.get("pdf"), "figure.pdf"
    elif "editable" in f:
        value, mapped_from = artifacts.get("svg"), "figure.svg"
    elif "source" in f or "trace" in f or "provenance" in f or "manifest" in f:
        value, mapped_from = artifacts.get("manifest"), "manifest"
    elif "qa" in f or "audit" in f or "check" in f:
        value, mapped_from = artifacts.get("qa_report"), "qa_report"
    elif "caption" in f or "legend" in f:
        value, mapped_from = artifacts.get("caption"), "caption"
    elif "figure" in f or "schematic" in f or "diagram" in f or "image" in f or "artwork" in f:
        value, mapped_from = artifacts.get("svg"), "figure.svg"
    elif "export" in f or "render" in f or "preview" in f:
        value, mapped_from = artifacts.get("pdf"), "figure.pdf"
    elif "change" in f or "revision" in f or "version" in f:
        value, mapped_from = artifacts.get("change_log"), "change_log"
    return {"value": value, "mapped_from": mapped_from,
            "generic_mapping": mapped_from is not None}


def run(args):
    input_dir = Path(args.input_dir)
    output_dir = Path(args.output_dir)
    work_dir = Path(args.work_dir)
    answer_path = Path(args.answer)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_path = input_dir / "case.json"
    errors, warnings, uncertainty, limitations = [], [], [], []

    case_id, output_contract = None, None
    if case_path.is_file():
        try:
            case = load_json(case_path)
            case_id = case.get("case_id") or case.get("id")
            output_contract = case.get("output_contract")
        except Exception as exc:
            errors.append({"kind": "case_json_invalid", "detail": str(exc)})
    else:
        errors.append({"kind": "missing_case_json"})

    manifest_path = work_dir / "reading-manifest.json"
    if manifest_path.is_file():
        manifest = load_json(manifest_path)
        if case_id is None:
            case_id = manifest.get("case_id")
        if output_contract is None:
            output_contract = manifest.get("output_contract")
    else:
        manifest = {"blocks": [], "sources": [], "images": [], "warnings": []}
        warnings.append({"kind": "missing_reading_manifest",
                         "detail": "run prepare.py first"})

    if not answer_path.is_file():
        errors.append({"kind": "missing_agent_answer", "detail": str(answer_path)})
        result = compose_result(case_id, "failure", {}, [], errors, warnings,
                                uncertainty, limitations, output_contract, {})
        (output_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({"status": "failure", "case_id": case_id, "errors": len(errors)}, ensure_ascii=False))
        return 1

    try:
        workorder = load_json(answer_path)
    except Exception as exc:
        errors.append({"kind": "answer_invalid", "detail": str(exc)})
        result = compose_result(case_id, "failure", {}, [], errors, warnings,
                                uncertainty, limitations, output_contract, {})
        (output_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({"status": "failure", "case_id": case_id, "errors": len(errors)}, ensure_ascii=False))
        return 1

    answer_sha = sha256_file(answer_path)
    artifacts = {"case_id": case_id, "answer_sha256": answer_sha}
    # semantic validation
    v_errors, v_warnings = render.validate(workorder, manifest)
    errors.extend(v_errors)
    warnings.extend(v_warnings)
    uncertainty.extend(workorder.get("uncertainty", []))
    conflicts = workorder.get("conflicts", [])

    scene = None
    layout_issues = None
    try:
        rendered = render.render(workorder, manifest, output_dir)
        artifacts.update({
            "svg": rendered["svg"], "png": rendered["png"], "pdf": rendered["pdf"],
        })
        scene = rendered.get("scene")
        layout_issues = rendered.get("layout_issues")
    except Exception as exc:
        errors.append({"kind": "render_failed", "detail": str(exc),
                       "traceback": traceback.format_exc()[:2000]})
        limitations.append("Rendering failed; SVG/PNG/PDF may be missing.")

    if "svg" in artifacts:
        cmyk_file, cmyk_detail = render.export_cmyk(output_dir)
        # CMYK is an optional print enhancement: record the result in qa/artifacts
        # but do not downgrade status (gs absence is not a scientific defect).
        artifacts["cmyk_pdf"] = cmyk_file
        artifacts["cmyk_detail"] = cmyk_detail
        render.write_manifest(workorder, manifest, scene, output_dir)
        render.write_change_log(workorder, manifest, answer_sha, output_dir)
        render.write_caption(workorder, output_dir)
        qa = render.write_qa(workorder, manifest, errors, warnings, output_dir,
                             artifacts, scene=scene, layout_issues=layout_issues)
        artifacts.update({
            "manifest": "manifest.json", "change_log": "change_log.json",
            "qa_report": "qa_report.json", "caption": "figure-caption.md",
        })
    else:
        qa = {}

    # status: any hard error blocks completion; warnings/conflicts/uncertainty
    # yield completed_with_review only when no hard error remains.
    if errors:
        status = "partial" if "svg" in artifacts else "failure"
    elif conflicts or uncertainty or warnings:
        status = "completed_with_review"
    else:
        status = "completed"

    result = compose_result(case_id, status, artifacts, manifest.get("sources", []),
                            errors, warnings, uncertainty, limitations,
                            output_contract, workorder, conflicts)
    (output_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"status": status, "case_id": case_id, "errors": len(errors),
                      "warnings": len(warnings)}, ensure_ascii=False))
    return 0


def compose_result(case_id, status, artifacts, sources, errors, warnings,
                   uncertainty, limitations, output_contract, workorder,
                   conflicts=None):
    coverage = []
    values = {}
    for field, declared in contract_fields(output_contract):
        m = map_contract_field(field, artifacts, status, sources, uncertainty)
        values[field] = m["value"]
        coverage.append({"field": field, "present": m["value"] is not None,
                         "mapped_from": m["mapped_from"],
                         "generic_mapping": m["generic_mapping"]})
    return {
        "case_id": case_id,
        "status": status,
        "skill_version": VERSION,
        "created_at": now_iso(),
        "artifacts": artifacts,
        "sources": sources,
        "uncertainty": uncertainty,
        "errors": errors,
        "warnings": warnings,
        "limitations": limitations,
        "conflicts": conflicts or [],
        "summary": {
            "entities": len(workorder.get("entities", [])),
            "relations": len(workorder.get("relations", [])),
            "containment": len(workorder.get("containment", [])),
            "series": len((workorder.get("data") or {}).get("series", [])),
            "legend_items": len((workorder.get("legend") or {}).get("items", [])),
        },
        "output_contract_original": output_contract,
        "output_contract_coverage": coverage,
        "output_contract_values": values,
        "input": {
            "directory_role": "supplied input",
            "answer_sha256": artifacts.get("answer_sha256"),
        },
    }


def check(args):
    """Validate-only preflight: report hard errors and warnings so the agent
    can fix the workorder before the (more expensive) render+finalize pass."""
    input_dir = Path(args.input_dir)
    work_dir = Path(args.work_dir)
    answer_path = Path(args.answer)
    case_id = None
    case_path = input_dir / "case.json"
    if case_path.is_file():
        try:
            case_id = load_json(case_path).get("case_id") or load_json(case_path).get("id")
        except Exception:
            pass
    manifest_path = work_dir / "reading-manifest.json"
    manifest = load_json(manifest_path) if manifest_path.is_file() else \
        {"blocks": [], "sources": [], "images": [], "warnings": []}
    if not answer_path.is_file():
        print(json.dumps({"ok": False, "case_id": case_id,
                          "errors": [{"kind": "missing_agent_answer", "detail": str(answer_path)}],
                          "warnings": []}, ensure_ascii=False))
        return 1
    try:
        workorder = load_json(answer_path)
    except Exception as exc:
        print(json.dumps({"ok": False, "case_id": case_id,
                          "errors": [{"kind": "answer_invalid", "detail": str(exc)}],
                          "warnings": []}, ensure_ascii=False))
        return 1
    errors, warnings = render.validate(workorder, manifest)
    print(json.dumps({"ok": not errors, "case_id": case_id,
                      "errors": errors, "warnings": warnings}, ensure_ascii=False))
    return 0 if not errors else 1


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--input-dir", required=True)
    r.add_argument("--answer", required=True)
    r.add_argument("--skill-dir", required=True)
    r.add_argument("--output-dir", required=True)
    r.add_argument("--work-dir", required=True)
    c = sub.add_parser("check")
    c.add_argument("--input-dir", required=True)
    c.add_argument("--answer", required=True)
    c.add_argument("--skill-dir", required=True)
    c.add_argument("--work-dir", required=True)
    args = ap.parse_args(argv)
    if args.cmd == "run":
        return run(args)
    if args.cmd == "check":
        return check(args)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
