#!/usr/bin/env python3
"""render.py — deterministic rendering for scientific schematics and data charts.

Consumes an agent_answer workorder and a reading manifest, validates source
binding and legend/data consistency, lays out entities by relation topology,
renders editable SVG (selectable text, semantic gid), 300 dpi PNG and
font-embedded PDF via matplotlib, and writes the source-trace manifest,
change log, caption and QA report.

Geometry is computed once in data units and shared by the SVG/PNG/PDF outputs
so the three artifacts remain consistent.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import unicodedata
from collections import deque
from datetime import datetime, timezone

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

# Deterministic SVG ids (clip-path hashes) across runs.
matplotlib.rcParams["svg.hashsalt"] = "figure-skill-v1"
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Polygon
from matplotlib.lines import Line2D

VERSION = "1.1.0"
UNIT = 0.08  # inches per data unit


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", s or "")).strip()


def sha256_text(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------
# Styling defaults
# --------------------------------------------------------------------------

TYPE_SHAPE = {
    "protein": "roundbox", "gene": "ellipse", "complex": "roundbox",
    "pathway": "roundbox", "process": "roundbox", "drug": "hexagon",
    "phenotype": "ellipse", "cell": "circle", "tissue": "circle",
    "molecule": "circle", "sample": "box", "condition": "box", "other": "box",
}

GROUP_COLOR = {
    "input": "#d9eaf7", "upstream": "#d9eaf7", "core": "#fdebd0",
    "downstream": "#d5f5e3", "output": "#d5f5e3", "control": "#eaecee",
    "other": "#fdfefe",
}

RELATION_COLORS = {
    "activation": "#1f618d",   # blue arrow
    "inhibition": "#c0392b",   # red T-bar
    "binding": "#7f8c8d",      # gray dashed line
}


def relation_visual(rtype):
    if rtype in TBAR_RELATIONS:
        return "inhibition", RELATION_COLORS["inhibition"]
    if rtype in ARROW_RELATIONS:
        return "activation", RELATION_COLORS["activation"]
    return "binding", RELATION_COLORS["binding"]

MARKER_SHAPE = {"o": "o", "s": "s", "^": "^", "v": "v", "d": "D", "none": "none"}

SERIES_COLORS = ["#1f77b4", "#d62728", "#2ca02c", "#ff7f0e", "#9467bd",
                 "#8c564b", "#17becf", "#7f7f7f", "#e377c2", "#bcbd22"]

ARROW_RELATIONS = {
    "activation", "activates", "upregulates", "up-regulation", "stimulates",
    "induces", "promotes", "increases", "enhances", "phosphorylation",
    "phosphorylates", "dephosphorylation", "dephosphorylates", "translocation",
    "translocates", "translocates_to", "recruits", "releases", "produces",
    "generates", "secretes", "converts_to", "catalyzes", "mediates", "drives",
    "cleaves", "sequence", "then", "causal", "leads_to", "results_in",
    "activates_via", "facilitates", "triggers",
}
TBAR_RELATIONS = {
    "inhibition", "inhibits", "downregulates", "down-regulation", "suppresses",
    "blocks", "represses", "reduces", "decreases", "prevents", "inactivates",
    "inactivates_by", "knocks_down", "silences", "antagonizes", "impairs",
    "attenuates", "abolishes",
}
LINE_RELATIONS = {
    "binding", "binds", "associates_with", "interacts_with", "binds_to",
    "dimerizes", "colocalizes", "correlates", "forms_complex_with",
    "part_of", "composes", "consists_of",
}

RELATION_DEFAULT_LABEL = {
    "activation": "activates", "activates": "activates",
    "inhibition": "inhibits", "inhibits": "inhibits",
    "upregulates": "up-regulates", "up-regulation": "up-regulates",
    "downregulates": "down-regulates", "down-regulation": "down-regulates",
    "stimulates": "stimulates", "induces": "induces", "promotes": "promotes",
    "increases": "increases", "enhances": "enhances", "suppresses": "suppresses",
    "blocks": "blocks", "represses": "represses", "reduces": "reduces",
    "decreases": "decreases", "prevents": "prevents", "inactivates": "inactivates",
    "knocks_down": "knocks down", "silences": "silences", "antagonizes": "antagonizes",
    "phosphorylation": "P", "phosphorylates": "P",
    "dephosphorylation": "-P", "dephosphorylates": "-P",
    "translocation": "translocates", "translocates": "translocates",
    "translocates_to": "translocates", "recruits": "recruits", "releases": "releases",
    "produces": "produces", "generates": "generates", "secretes": "secretes",
    "converts_to": "converts to", "catalyzes": "catalyzes", "mediates": "mediates",
    "drives": "drives", "cleaves": "cleaves", "sequence": "then", "then": "then",
    "causal": "leads to", "leads_to": "leads to", "results_in": "leads to",
    "triggers": "triggers", "facilitates": "facilitates",
    "binding": "binds", "binds": "binds", "binds_to": "binds",
    "associates_with": "associates", "interacts_with": "interacts",
    "dimerizes": "dimerizes", "colocalizes": "colocalizes", "correlates": "correlates",
    "forms_complex_with": "complex", "part_of": "part of",
}


def wrap_label(label: str, width: int = 18) -> list[str]:
    label = label.strip()
    if len(label) <= width:
        return [label]
    words = label.split()
    if len(words) > 1:
        lines, cur = [], ""
        for w in words:
            if len(cur) + len(w) + 1 <= width:
                cur = (cur + " " + w).strip()
            else:
                if cur:
                    lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
        return lines[:3]
    # single long token: hard wrap
    return [label[i:i + width] for i in range(0, len(label), width)][:3]


# --------------------------------------------------------------------------
# Validation
# --------------------------------------------------------------------------

def _find_quote(manifest, source_id, quote):
    q = norm(quote)
    if not q:
        return False
    for b in manifest.get("blocks", []):
        if b["source_id"] == source_id and q in norm(b["text"]):
            return True
    # also allow matching the whole source's joined text (for CSVs)
    for s in manifest.get("sources", []):
        if s["source_id"] == source_id and q in norm(s.get("text", "")):
            return True
    return False


def _value_in_manifest(manifest, value_str):
    v = norm(value_str)
    if not v:
        return True
    for b in manifest.get("blocks", []):
        if v in norm(b["text"]):
            return True
    for s in manifest.get("sources", []):
        if v in norm(s.get("text", "")):
            return True
    return False


GREEK = {"α": "alpha", "β": "beta", "γ": "gamma", "δ": "delta", "ε": "epsilon",
         "ζ": "zeta", "η": "eta", "θ": "theta", "ι": "iota", "κ": "kappa",
         "λ": "lambda", "μ": "mu", "ν": "nu", "ξ": "xi", "ο": "omicron",
         "π": "pi", "ρ": "rho", "σ": "sigma", "τ": "tau", "υ": "upsilon",
         "φ": "phi", "χ": "chi", "ψ": "psi", "ω": "omega"}


def sci_norm(s: str) -> str:
    """Normalize a scientific label for traceability: lower-case, Greek letters
    to names, punctuation to spaces. TNF-α == TNF-alpha == tnf alpha."""
    s = unicodedata.normalize("NFKC", s or "").lower()
    for g, name in GREEK.items():
        s = s.replace(g, name)
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _label_in_manifest(manifest, label):
    q = sci_norm(label)
    if not q or len(q) < 3:
        return False
    for b in manifest.get("blocks", []):
        if q in sci_norm(b["text"]):
            return True
    for s in manifest.get("sources", []):
        if q in sci_norm(s.get("text", "")):
            return True
    return False


def validate(workorder, manifest):
    errors, warnings = [], []
    ents = workorder.get("entities", [])
    ids = [e.get("id") for e in ents]
    ftype = workorder.get("figure_type", "relationship_schematic")
    is_chart = ftype in ("bar_chart", "line_chart", "scatter")
    if not is_chart and not ents:
        errors.append({"kind": "no_entities", "detail": "schematic answer has no entities"})
    if is_chart:
        series = (workorder.get("data") or {}).get("series", [])
        if not series:
            errors.append({"kind": "no_series", "detail": "chart answer has no data series"})
        for idx, s in enumerate(series):
            sid = s.get("id", idx)
            if not s.get("points"):
                errors.append({"kind": "series_no_points", "id": sid})
            for ev in s.get("evidence", []):
                if not _find_quote(manifest, ev.get("source_id"), ev.get("quote")):
                    errors.append({"kind": "evidence_not_found", "id": sid,
                                   "source_id": ev.get("source_id"),
                                   "quote": (ev.get("quote") or "")[:80]})
            for p in s.get("points", []):
                for key in ("x", "y"):
                    v = p.get(key)
                    if isinstance(v, (int, float)) and not isinstance(v, bool):
                        if not _value_in_manifest(manifest, str(v)):
                            errors.append({"kind": "value_not_in_source",
                                           "id": sid, "value": str(v)})
                if p.get("y") is None:
                    errors.append({"kind": "point_missing_y", "id": sid,
                                   "point": p.get("x")})
    seen = set()
    label_of = {}
    for e in ents:
        if not e.get("id"):
            errors.append({"kind": "entity_missing_id"})
        elif e["id"] in seen:
            errors.append({"kind": "duplicate_entity_id", "id": e["id"]})
        seen.add(e.get("id"))
        if not e.get("label"):
            errors.append({"kind": "entity_missing_label", "id": e.get("id")})
        else:
            label_of[e["id"]] = e["label"]
    for e in ents:
        if not e.get("evidence"):
            if e.get("label") and not _label_in_manifest(manifest, e["label"]):
                errors.append({"kind": "entity_not_traceable", "id": e.get("id"),
                               "label": e.get("label")})
            else:
                warnings.append({"kind": "no_evidence", "id": e.get("id"),
                                 "detail": "entity lacks an evidence quote; traceability relies on label match"})
            continue
        for ev in e.get("evidence", []):
            if not _find_quote(manifest, ev.get("source_id"), ev.get("quote")):
                if e.get("label") and _label_in_manifest(manifest, e["label"]):
                    warnings.append({"kind": "evidence_quote_not_verbatim",
                                     "id": e.get("id"), "label": e.get("label"),
                                     "source_id": ev.get("source_id")})
                else:
                    errors.append({"kind": "evidence_not_found", "id": e.get("id"),
                                   "label": e.get("label"),
                                   "source_id": ev.get("source_id"),
                                   "quote": (ev.get("quote") or "")[:80]})
    rels = workorder.get("relations", [])
    for r in rels:
        if r.get("subject") not in ids:
            errors.append({"kind": "relation_bad_endpoint", "id": r.get("id"), "subject": r.get("subject")})
        if r.get("object") not in ids:
            errors.append({"kind": "relation_bad_endpoint", "id": r.get("id"), "object": r.get("object")})
        sub_label = label_of.get(r.get("subject"), "")
        obj_label = label_of.get(r.get("object"), "")
        for ev in r.get("evidence", []):
            if not _find_quote(manifest, ev.get("source_id"), ev.get("quote")):
                if (sub_label and _label_in_manifest(manifest, sub_label)) and \
                   (obj_label and _label_in_manifest(manifest, obj_label)):
                    warnings.append({"kind": "evidence_quote_not_verbatim",
                                     "id": r.get("id"), "subject": sub_label,
                                     "object": obj_label, "source_id": ev.get("source_id")})
                else:
                    errors.append({"kind": "evidence_not_found", "id": r.get("id"),
                                   "subject": sub_label, "object": obj_label,
                                   "source_id": ev.get("source_id"),
                                   "quote": (ev.get("quote") or "")[:80]})
    for c in workorder.get("containment", []):
        if c.get("container") not in ids:
            errors.append({"kind": "containment_bad_container", "container": c.get("container")})
        for m in c.get("members", []):
            if m not in ids:
                errors.append({"kind": "containment_bad_member", "member": m})
    # legend / data consistency
    data = workorder.get("data")
    legend_items = (workorder.get("legend") or {}).get("items") or []
    if data and data.get("series"):
        series = data["series"]
        if legend_items and len(legend_items) != len(series):
            warnings.append({"kind": "legend_count_mismatch",
                             "legend": len(legend_items), "series": len(series),
                             "detail": "legend items should match data series one-to-one"})
    return errors, warnings


# --------------------------------------------------------------------------
# Layout (schematics)
# --------------------------------------------------------------------------

def assign_levels(entities, relations):
    ids = [e["id"] for e in entities]
    adj = {i: [] for i in ids}
    indeg = {i: 0 for i in ids}
    for r in relations:
        s, o = r.get("subject"), r.get("object")
        if s in adj and o in adj:
            adj[s].append(o)
            indeg[o] += 1
    q = deque([i for i in ids if indeg[i] == 0])
    order = []
    while q:
        n = q.popleft()
        order.append(n)
        for m in adj[n]:
            indeg[m] -= 1
            if indeg[m] == 0:
                q.append(m)
    order += [i for i in ids if i not in order]
    level = {i: 0 for i in ids}
    for n in order:
        for m in adj[n]:
            level[m] = max(level[m], level[n] + 1)
    return level, order


GROUP_ORDER = {"input": 0, "upstream": 1, "core": 2, "downstream": 3,
               "output": 4, "control": 5, "other": 6}


def build_scene(workorder):
    ents = workorder.get("entities", [])
    rels = workorder.get("relations", [])
    containment = workorder.get("containment", [])
    orientation = workorder.get("orientation", "auto")

    level, order = assign_levels(ents, rels)
    ent_by_id = {e["id"]: e for e in ents}
    levels: dict[int, list[str]] = {}
    for i in order:
        levels.setdefault(level[i], []).append(i)
    for lv in levels:
        levels[lv].sort(key=lambda i: (GROUP_ORDER.get(
            ent_by_id[i].get("group", "other"), 9),
            next((k for k, e in enumerate(ents) if e["id"] == i), 0)))

    box = {}
    for e in ents:
        lines = wrap_label(e.get("label", ""))
        w = max(8, min(14, 1.0 * max(len(x) for x in lines) + 3))
        h = 6.5 + 2.6 * (len(lines) - 1)
        shape = e.get("shape") or TYPE_SHAPE.get(e.get("type"), "box")
        fill = e.get("fill") or GROUP_COLOR.get(e.get("group", "other"), "#fdfefe")
        box[e["id"]] = {"label_lines": lines, "w": w, "h": h,
                        "shape": shape, "fill": fill,
                        "type": e.get("type"), "group": e.get("group", "other"),
                        "x": 0.0, "y": 0.0}

    num_levels = max(levels) + 1 if levels else 1
    max_rows = max(len(v) for v in levels.values()) if levels else 1
    col_w = 15.0
    row_h = 14.0
    margin = 6.0

    for lv, members in levels.items():
        xc = margin + lv * col_w + col_w / 2
        total_h = max_rows * row_h
        start_y = margin + total_h / 2
        k = len(members)
        for j, i in enumerate(members):
            yc = start_y - (k - 1) * row_h / 2 + j * row_h if k > 1 else start_y
            if orientation == "top_to_bottom":
                yc = margin + lv * row_h + row_h / 2
                xc = margin + (j + 0.5) * col_w
            box[i]["x"] = xc - box[i]["w"] / 2
            box[i]["y"] = yc - box[i]["h"] / 2

    # containment: expand container box around members
    containers = []
    for c in containment:
        cid = c["container"]
        mids = [m for m in c.get("members", []) if m in box]
        if not mids:
            continue
        pad = 4.0
        xmin = min(box[m]["x"] for m in mids) - pad
        xmax = max(box[m]["x"] + box[m]["w"] for m in mids) + pad
        ymin = min(box[m]["y"] for m in mids) - pad
        ymax = max(box[m]["y"] + box[m]["h"] for m in mids) + pad
        box[cid]["x"] = xmin
        box[cid]["y"] = ymin
        box[cid]["w"] = xmax - xmin
        box[cid]["h"] = ymax - ymin
        containers.append(cid)

    max_x = max((b["x"] + b["w"] for b in box.values()), default=100) + margin
    max_y = max((b["y"] + b["h"] for b in box.values()), default=60) + margin
    W = max(60.0, min(240.0, max_x))
    H = max(40.0, min(160.0, max_y))
    return {"box": box, "levels": levels, "containers": containers,
            "W": W, "H": H, "orientation": orientation}


# --------------------------------------------------------------------------
# SVG post-process
# --------------------------------------------------------------------------

def postprocess_svg(svg_path, case_id, figure_type, title):
    text = svg_path.read_text(encoding="utf-8")
    attrs = f'data-case-id="{case_id or ""}" data-figure-type="{figure_type}" data-title="{title or ""}"'
    text = re.sub(r"<svg ", f"<svg {attrs} ", text, count=1)
    # strip volatile timestamp for deterministic output
    text = re.sub(r"<dc:date>[^<]*</dc:date>", "<dc:date></dc:date>", text)
    meta = (f"  <desc>case_id={case_id}; figure_type={figure_type}; "
            f"editable SVG source with selectable text and semantic gid.</desc>\n")
    text = text.replace("</svg>", meta + "</svg>", 1)
    svg_path.write_text(text, encoding="utf-8")


# --------------------------------------------------------------------------
# Schematic drawing (matplotlib)
# --------------------------------------------------------------------------

def _connector(box, src, dst):
    sx = box[src]; dx = box[dst]
    sxc, syc = sx["x"] + sx["w"] / 2, sx["y"] + sx["h"] / 2
    dxc, dyc = dx["x"] + dx["w"] / 2, dx["y"] + dx["h"] / 2
    if abs(dxc - sxc) >= abs(dyc - syc):
        if dxc >= sxc:
            return (sx["x"] + sx["w"], syc), (dx["x"], dyc), "h"
        return (sx["x"], syc), (dx["x"] + dx["w"], dyc), "h"
    if dyc >= syc:
        return (sxc, sx["y"]), (dxc, dx["y"] + dx["h"]), "v"
    return (sxc, sx["y"] + sx["h"]), (dxc, dx["y"]), "v"


def _draw_shape(ax, b, gid):
    x, y, w, h = b["x"], b["y"], b["w"], b["h"]
    fill, ec = b["fill"], "#34495e"
    if b["shape"] == "ellipse":
        from matplotlib.patches import Ellipse
        p = Ellipse((x + w / 2, y + h / 2), w, h, fc=fill, ec=ec, lw=1.3)
    elif b["shape"] == "circle":
        from matplotlib.patches import Circle
        r = max(w, h) / 2
        p = Circle((x + w / 2, y + h / 2), r, fc=fill, ec=ec, lw=1.3)
    elif b["shape"] == "hexagon":
        from matplotlib.patches import RegularPolygon
        p = RegularPolygon((x + w / 2, y + h / 2), 6, radius=max(w, h) / 2,
                           fc=fill, ec=ec, lw=1.3)
    elif b["shape"] == "box":
        p = FancyBboxPatch((x, y), w, h, boxstyle="square,pad=0.0",
                           fc=fill, ec=ec, lw=1.3)
    else:
        p = FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.2",
                           fc=fill, ec=ec, lw=1.3)
    p.set_gid(gid)
    ax.add_patch(p)
    return p


def _draw_relation(ax, box, rel, gid, color, scene=None, placed=None):
    # Straight edge-to-edge connectors (proven baseline). scene/placed are kept
    # for caller compatibility but not used; label sits at the segment midpoint.
    src, dst = rel["subject"], rel["object"]
    (x1, y1), (x2, y2), _ = _connector(box, src, dst)
    rtype = rel.get("type")
    label = rel.get("label") or RELATION_DEFAULT_LABEL.get(rtype, "")
    lw = 1.4
    if rtype in ARROW_RELATIONS:
        gap = 2.5
        if abs(x2 - x1) >= abs(y2 - y1):
            ex = x2 - gap if x2 > x1 else x2 + gap
            p2 = (ex, y2)
        else:
            ey = y2 - gap if y2 > y1 else y2 + gap
            p2 = (x2, ey)
        a = FancyArrowPatch((x1, y1), p2, arrowstyle="-|>", mutation_scale=13,
                            color=color, lw=lw, shrinkA=0, shrinkB=0)
        a.set_gid(gid)
        ax.add_patch(a)
    elif rtype in TBAR_RELATIONS:
        gap = 2.0
        if abs(x2 - x1) >= abs(y2 - y1):
            ex = x2 - gap if x2 > x1 else x2 + gap
            line = Line2D([x1, ex], [y1, y2], color=color, lw=lw,
                          solid_capstyle="round")
            line.set_gid(gid)
            ax.add_line(line)
            bar = Line2D([ex, ex], [y2 - 2.2, y2 + 2.2], color=color, lw=2.6,
                         solid_capstyle="round")
            bar.set_gid(gid + ":bar")
            ax.add_line(bar)
        else:
            ey = y2 - gap if y2 > y1 else y2 + gap
            line = Line2D([x1, x2], [y1, ey], color=color, lw=lw,
                          solid_capstyle="round")
            line.set_gid(gid)
            ax.add_line(line)
            bar = Line2D([x2 - 2.2, x2 + 2.2], [ey, ey], color=color, lw=2.6,
                         solid_capstyle="round")
            bar.set_gid(gid + ":bar")
            ax.add_line(bar)
    else:
        line = Line2D([x1, x2], [y1, y2], color=color, lw=lw,
                      linestyle=(0, (4, 3)), solid_capstyle="round")
        line.set_gid(gid)
        ax.add_line(line)
    if label:
        mx, my = (x1 + x2) / 2, (y1 + y2) / 2
        t = ax.text(mx, my + 0.6, label, ha="center", va="bottom",
                    fontsize=6.5, color=color)
        t.set_gid(gid + ":label")
    return


def _edge_polyline(box, rel, scene=None):
    """Reconstruct the edge path (straight connector) for geometric QA."""
    src, dst = rel["subject"], rel["object"]
    (x1, y1), (x2, y2), _ = _connector(box, src, dst)
    return [(x1, y1), (x2, y2)]


def _orient(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _on_seg(a, b, c):
    return (min(a[0], b[0]) <= c[0] <= max(a[0], b[0]) and
            min(a[1], b[1]) <= c[1] <= max(a[1], b[1]))


def _seg_intersect(p1, p2, p3, p4):
    d1 = _orient(p3, p4, p1)
    d2 = _orient(p3, p4, p2)
    d3 = _orient(p1, p2, p3)
    d4 = _orient(p1, p2, p4)
    if ((d1 > 0 and d2 < 0) or (d1 < 0 and d2 > 0)) and \
       ((d3 > 0 and d4 < 0) or (d3 < 0 and d4 > 0)):
        return True
    return (d1 == 0 and _on_seg(p3, p4, p1)) or (d2 == 0 and _on_seg(p3, p4, p2)) or \
           (d3 == 0 and _on_seg(p1, p2, p3)) or (d4 == 0 and _on_seg(p1, p2, p4))


def _seg_rect_intersect(p, q, rect):
    x0, y0, x1, y1 = rect
    if (x0 <= p[0] <= x1 and y0 <= p[1] <= y1) or (x0 <= q[0] <= x1 and y0 <= q[1] <= y1):
        return True
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    for i in range(4):
        if _seg_intersect(p, q, corners[i], corners[(i + 1) % 4]):
            return True
    return False


def detect_layout_issues(box, workorder, scene):
    """Report edge-edge crossings and edge-box crossings (straight/arc polyline
    approximation). Informational QA, not a scientific correctness gate."""
    rels = [r for r in workorder.get("relations", [])
            if r.get("type") not in ("contains", "part_of")
            and r.get("subject") in box and r.get("object") in box]
    polylines = [(r["id"], _edge_polyline(box, r, scene),
                  r.get("subject"), r.get("object")) for r in rels]
    crossings, box_crossings = [], []
    for i, (rid, poly, rs, ro) in enumerate(polylines):
        for eid, b in box.items():
            if eid in (rs, ro):
                continue
            rect = (b["x"], b["y"], b["x"] + b["w"], b["y"] + b["h"])
            for k in range(len(poly) - 1):
                if _seg_rect_intersect(poly[k], poly[k + 1], rect):
                    box_crossings.append({"edge": rid, "box": eid})
                    break
        for j in range(i + 1, len(polylines)):
            rjd, poly2, rs2, ro2 = polylines[j]
            if rs in (rs2, ro2) or ro in (rs2, ro2):
                continue  # shared endpoint: edges legitimately meet at a node
            hit = False
            for k in range(len(poly) - 1):
                for m in range(len(poly2) - 1):
                    if _seg_intersect(poly[k], poly[k + 1], poly2[m], poly2[m + 1]):
                        crossings.append({"edge_a": rid, "edge_b": rjd})
                        hit = True
                        break
                if hit:
                    break
    return {"edge_crossings": crossings, "box_crossings": box_crossings,
            "edge_crossing_count": len(crossings),
            "box_crossing_count": len(box_crossings)}


def draw_schematic(workorder, scene, fig):
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, scene["W"])
    ax.set_ylim(0, scene["H"])
    ax.axis("off")
    box = scene["box"]

    # containment boxes first (background)
    for cid in scene["containers"]:
        b = box[cid]
        p = FancyBboxPatch((b["x"], b["y"]), b["w"], b["h"],
                           boxstyle="round,pad=0.3", fc="#ffffff", ec="#aab7b8",
                           lw=1.1, linestyle=(0, (5, 3)))
        p.set_gid(f"containment:{cid}")
        ax.add_patch(p)

    # entities (containers are drawn as dashed boxes above; do not double-fill)
    container_ids = {c["container"] for c in workorder.get("containment", [])}
    for e in workorder["entities"]:
        gid = f"entity:{e['id']}"
        b = box[e["id"]]
        if e["id"] in container_ids:
            # label sits at the top-left inside the containment box
            t = ax.text(b["x"] + 0.8, b["y"] + b["h"] - 0.8, e.get("label", ""),
                        ha="left", va="top", fontsize=7.5, fontweight="bold",
                        color="#34495e")
            t.set_gid(gid + ":label")
            continue
        _draw_shape(ax, b, gid)
        cx = b["x"] + b["w"] / 2
        cy = b["y"] + b["h"] / 2
        text = "\n".join(b["label_lines"])
        t = ax.text(cx, cy, text, ha="center", va="center",
                    fontsize=7.5, color="#1b2631", linespacing=1.15)
        t.set_gid(gid + ":label")

    # relations
    for r in workorder.get("relations", []):
        if r.get("type") in ("contains", "part_of"):
            continue  # rendered as containment, but still recorded in manifest
        if r.get("subject") not in box or r.get("object") not in box:
            continue  # endpoint missing; already reported as a validation error
        _, color = relation_visual(r.get("type"))
        _draw_relation(ax, box, r, f"relation:{r['id']}", color, scene)

    # legend: auto-generated from the relation types actually drawn,
    # so the legend always matches the arrows/T-bars in the figure.
    rel_kinds = []
    for r in workorder.get("relations", []):
        if r.get("type") in ("contains", "part_of"):
            continue
        kind = relation_visual(r.get("type"))[0]
        if kind not in rel_kinds:
            rel_kinds.append(kind)
    order = ["activation", "inhibition", "binding"]
    items = [{"label": t, "shape": t, "color": RELATION_COLORS[t]}
             for t in order if t in rel_kinds]
    if items:
        lx, ly = 2.0, scene["H"] - 2.0
        for k, it in enumerate(items):
            y = ly - k * 3.4
            color = it["color"]
            if it["shape"] == "activation":
                a = FancyArrowPatch((lx, y), (lx + 4.5, y), arrowstyle="-|>",
                                    mutation_scale=10, color=color, lw=1.6)
                a.set_gid(f"legend:L{k}")
                ax.add_patch(a)
            elif it["shape"] == "inhibition":
                line = Line2D([lx, lx + 4.5], [y, y], color=color, lw=1.4)
                line.set_gid(f"legend:L{k}")
                ax.add_line(line)
                bar = Line2D([lx + 4.5, lx + 4.5], [y - 1.4, y + 1.4], color=color, lw=2.2)
                bar.set_gid(f"legend:L{k}:bar")
                ax.add_line(bar)
            else:
                line = Line2D([lx, lx + 4.5], [y, y], color=color, lw=1.4,
                              linestyle=(0, (4, 3)))
                line.set_gid(f"legend:L{k}")
                ax.add_line(line)
            t = ax.text(lx + 6.0, y, it["label"], ha="left", va="center",
                        fontsize=6.5, color="#1b2631")
            t.set_gid(f"legend:L{k}:label")

    # title
    if workorder.get("title"):
        t = ax.text(scene["W"] / 2, scene["H"] - 1.2, workorder["title"],
                    ha="center", va="top", fontsize=9, fontweight="bold", color="#1b2631")
        t.set_gid("title")
    return ax


# --------------------------------------------------------------------------
# Chart drawing
# --------------------------------------------------------------------------

def _point_errors(s, pts):
    """Return (lo, hi) arrays or None, from series-level or point-level errors."""
    ser_err = s.get("error")
    if ser_err is not None:
        return [ser_err] * len(pts), [ser_err] * len(pts)
    lo = [p.get("error_lo", p.get("error")) for p in pts]
    hi = [p.get("error_hi", p.get("error")) for p in pts]
    if any(v is not None for v in lo) or any(v is not None for v in hi):
        lo = [v if v is not None else hi[i] for i, v in enumerate(lo)]
        hi = [v if v is not None else lo[i] for i, v in enumerate(hi)]
        return lo, hi
    return None, None


def draw_chart(workorder, fig):
    data = workorder.get("data") or {}
    series = data.get("series") or []
    orientation = data.get("orientation", "vertical")
    ax = fig.add_subplot(111)
    ftype = workorder.get("figure_type", "bar_chart")
    x_vals = (data.get("x") or {}).get("values")
    use_cat = bool(x_vals) and all(isinstance(v, str) for v in x_vals)
    for idx, s in enumerate(series):
        color = s.get("color") or SERIES_COLORS[idx % len(SERIES_COLORS)]
        marker = MARKER_SHAPE.get(s.get("marker", "none"), "none")
        pts = [p for p in s.get("points", []) if p.get("y") is not None]
        xs = [p["x"] if p.get("x") is not None else i for i, p in enumerate(pts)]
        ys = [p["y"] for p in pts]
        gid = f"series:{s.get('id', idx)}"
        lo, hi = _point_errors(s, pts)
        yerr = [lo, hi] if lo is not None else None
        if ftype == "scatter":
            coll = ax.scatter(xs, ys, color=color, marker=marker, label=s.get("label"),
                              edgecolors="white", linewidths=0.5, zorder=3)
            coll.set_gid(gid)
            if yerr is not None:
                ax.errorbar(xs, ys, yerr=yerr, fmt="none", ecolor=color,
                            elinewidth=1.0, capsize=2.0, zorder=4)
        elif ftype == "line_chart":
            lines = ax.plot(xs, ys, color=color, marker=marker if marker != "none" else None,
                            label=s.get("label"), lw=1.6, zorder=3)
            if lines:
                lines[0].set_gid(gid)
            if yerr is not None:
                ax.errorbar(xs, ys, yerr=yerr, fmt="none", ecolor=color,
                            elinewidth=1.0, capsize=2.0, zorder=4)
        else:
            if orientation == "horizontal":
                if len(series) > 1:
                    pos = [i + idx * 0.8 / len(series) for i in range(len(xs))]
                    bars = ax.barh(pos, ys, height=0.7 / len(series), color=color,
                                   label=s.get("label"), xerr=yerr, capsize=2.0, zorder=3)
                else:
                    bars = ax.barh(xs, ys, height=0.6, color=color, label=s.get("label"),
                                   xerr=yerr, capsize=2.0, zorder=3)
            else:
                if len(series) > 1:
                    pos = [i + idx * 0.8 / len(series) for i in range(len(xs))]
                    bars = ax.bar(pos, ys, width=0.7 / len(series), color=color,
                                  label=s.get("label"), yerr=yerr, capsize=2.0, zorder=3)
                else:
                    bars = ax.bar(xs, ys, width=0.6, color=color, label=s.get("label"),
                                  yerr=yerr, capsize=2.0, zorder=3)
            for p in bars.patches:
                p.set_gid(gid)
    xd = data.get("x") or {}
    yd = data.get("y") or {}
    xlabel = xd.get("label", "")
    ylabel = yd.get("label", "")
    if xd.get("unit"):
        xlabel = f"{xlabel} ({xd['unit']})" if xlabel else xd["unit"]
    if yd.get("unit"):
        ylabel = f"{ylabel} ({yd['unit']})" if ylabel else yd["unit"]
    if orientation == "horizontal":
        ax.set_xlabel(ylabel, fontsize=8)
        ax.set_ylabel(xlabel, fontsize=8)
    else:
        ax.set_xlabel(xlabel, fontsize=8)
        ax.set_ylabel(ylabel, fontsize=8)
    if (xd.get("scale") == "log") and orientation != "horizontal":
        ax.set_xscale("log")
    if (yd.get("scale") == "log") and orientation != "horizontal":
        ax.set_yscale("log")
    if (yd.get("scale") == "log") and orientation == "horizontal":
        ax.set_xscale("log")
    if use_cat:
        if orientation == "horizontal":
            ax.set_yticks(range(len(x_vals)))
            ax.set_yticklabels(x_vals, fontsize=7)
        else:
            ax.set_xticks(range(len(x_vals)))
            ax.set_xticklabels(x_vals, fontsize=7, rotation=30, ha="right")
    ax.tick_params(labelsize=7)
    ax.grid(axis="x" if orientation == "horizontal" else "y", linestyle="--",
            linewidth=0.4, color="#d5dbdb", zorder=0)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    if series:
        ax.legend(fontsize=7, frameon=False, loc="best")
    if workorder.get("title"):
        ax.set_title(workorder["title"], fontsize=9, fontweight="bold")
    return ax


# --------------------------------------------------------------------------
# Render orchestration
# --------------------------------------------------------------------------

def render(workorder, manifest, output_dir):
    output_dir.mkdir(parents=True, exist_ok=True)
    figure_type = workorder.get("figure_type", "relationship_schematic")
    is_chart = figure_type in ("bar_chart", "line_chart", "scatter")

    svg_path = output_dir / "figure.svg"
    png_path = output_dir / "figure.png"
    pdf_path = output_dir / "figure.pdf"

    scene = None
    layout_issues = None
    if is_chart:
        fig = plt.figure(figsize=(6.0, 4.0), dpi=100)
        draw_chart(workorder, fig)
    else:
        scene = build_scene(workorder)
        fig = plt.figure(figsize=(scene["W"] * UNIT, scene["H"] * UNIT), dpi=100)
        draw_schematic(workorder, scene, fig)
        layout_issues = detect_layout_issues(scene["box"], workorder, scene)

    matplotlib.rcParams["svg.fonttype"] = "none"
    matplotlib.rcParams["pdf.fonttype"] = 42
    matplotlib.rcParams["ps.fonttype"] = 42
    fig.savefig(svg_path, format="svg")
    fig.savefig(png_path, dpi=300)
    fig.savefig(pdf_path, format="pdf")
    plt.close(fig)

    postprocess_svg(svg_path, workorder.get("case_id"), figure_type,
                    workorder.get("title", ""))
    return {
        "svg": str(svg_path.name),
        "png": str(png_path.name),
        "pdf": str(pdf_path.name),
        "scene": scene,
        "layout_issues": layout_issues,
    }


# --------------------------------------------------------------------------
# Sidecar writers
# --------------------------------------------------------------------------

def export_cmyk(output_dir):
    """Optional CMYK PDF for print journals via Ghostscript.

    Returns (filename, detail). Returns (None, reason) when gs is unavailable or
    fails, so the color-space limitation is recorded instead of silently claimed.
    """
    pdf = output_dir / "figure.pdf"
    out = output_dir / "figure-cmyk.pdf"
    if not pdf.is_file():
        return None, "no source pdf"
    try:
        proc = subprocess.run(
            ["gs", "-dSAFER", "-dBATCH", "-dNOPAUSE", "-sDEVICE=pdfwrite",
             "-dColorConversionStrategy=CMYK", "-dProcessColorModel=/DeviceCMYK",
             "-dPDFSETTINGS=/prepress", "-dEmbedAllFonts=true",
             f"-sOutputFile={out}", str(pdf)],
            capture_output=True, text=True, timeout=180)
    except FileNotFoundError:
        return None, ("ghostscript (gs) unavailable; see references/export-presets.md "
                      "for the manual RGB->CMYK recipe")
    except Exception as exc:
        return None, f"gs error: {str(exc)[:200]}"
    if out.is_file() and out.stat().st_size > 0:
        return "figure-cmyk.pdf", "ghostscript CMYK conversion (prepress, fonts embedded)"
    return None, (proc.stderr or proc.stdout or "")[-200:]


def write_manifest(workorder, manifest, scene, output_dir):
    ents = {e["id"]: e for e in workorder.get("entities", [])}
    elements = []
    for e in workorder.get("entities", []):
        elements.append({"gid": f"entity:{e['id']}", "kind": "entity",
                         "id": e["id"], "label": e.get("label"),
                         "type": e.get("type"), "group": e.get("group"),
                         "evidence": e.get("evidence", [])})
    for r in workorder.get("relations", []):
        elements.append({"gid": f"relation:{r['id']}", "kind": "relation",
                         "id": r["id"], "subject": r.get("subject"),
                         "object": r.get("object"), "type": r.get("type"),
                         "label": r.get("label"),
                         "evidence": r.get("evidence", [])})
    for c in workorder.get("containment", []):
        elements.append({"gid": f"containment:{c['container']}", "kind": "containment",
                         "container": c.get("container"), "members": c.get("members"),
                         "evidence": c.get("evidence", [])})
    legend = workorder.get("legend") or {}
    for k, it in enumerate(legend.get("items", [])):
        elements.append({"gid": f"legend:L{k}", "kind": "legend", "label": it.get("label"),
                         "color": it.get("color"), "evidence": it.get("evidence", [])})
    data = workorder.get("data") or {}
    for idx, s in enumerate(data.get("series", [])):
        elements.append({"gid": f"series:{s.get('id', idx)}", "kind": "series",
                         "label": s.get("label"), "points": len(s.get("points", [])),
                         "evidence": s.get("evidence", [])})
    out = {
        "case_id": workorder.get("case_id"),
        "figure_type": workorder.get("figure_type"),
        "title": workorder.get("title"),
        "elements": elements,
        "sources": manifest.get("sources", []),
        "created_at": now_iso(),
    }
    (output_dir / "manifest.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def write_change_log(workorder, manifest, answer_sha, output_dir):
    log = {
        "case_id": workorder.get("case_id"),
        "created_at": now_iso(),
        "answer_sha256": answer_sha,
        "figure_type": workorder.get("figure_type"),
        "changes": workorder.get("changes", []),
        "entity_count": len(workorder.get("entities", [])),
        "relation_count": len(workorder.get("relations", [])),
        "series_count": len((workorder.get("data") or {}).get("series", [])),
    }
    (output_dir / "change_log.json").write_text(json.dumps(log, ensure_ascii=False, indent=2), encoding="utf-8")
    return log


def write_caption(workorder, output_dir):
    lines = [workorder.get("title", "Untitled"), ""]
    if workorder.get("caption"):
        lines.append(workorder["caption"])
        lines.append("")
    data = workorder.get("data") or {}
    if data.get("x") or data.get("y"):
        xd, yd = data.get("x") or {}, data.get("y") or {}
        axis = []
        if xd.get("label"):
            axis.append(f"x: {xd['label']}" + (f" ({xd['unit']})" if xd.get("unit") else ""))
        if yd.get("label"):
            axis.append(f"y: {yd['label']}" + (f" ({yd['unit']})" if yd.get("unit") else ""))
        if axis:
            lines.append("; ".join(axis))
            lines.append("")
    legend = workorder.get("legend") or {}
    if legend.get("items"):
        lines.append("Legend: " + ", ".join(it.get("label", "") for it in legend["items"]))
    (output_dir / "figure-caption.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_qa(workorder, manifest, errors, warnings, output_dir, artifacts, scene=None,
             layout_issues=None):
    series_count = len((workorder.get("data") or {}).get("series", []))
    legend_count = len((workorder.get("legend") or {}).get("items", []))
    hard_evidence_errors = [e for e in errors if e["kind"] == "evidence_not_found"]
    exports = {
        "svg_text_selectable": True,
        "png_dpi": 300,
        "pdf_font_embedded": True,
        "color_space": "sRGB (all fills and strokes are hex #rrggbb by construction)",
        "cmyk_pdf": artifacts.get("cmyk_pdf"),
        "cmyk_detail": artifacts.get("cmyk_detail"),
    }
    if scene:
        exports["dimensions_mm"] = {
            "width": round(scene["W"] * UNIT * 25.4, 1),
            "height": round(scene["H"] * UNIT * 25.4, 1),
        }
    qa = {
        "case_id": workorder.get("case_id"),
        "created_at": now_iso(),
        "errors": errors,
        "warnings": warnings,
        "entity_count": len(workorder.get("entities", [])),
        "relation_count": len(workorder.get("relations", [])),
        "containment_count": len(workorder.get("containment", [])),
        "series_count": series_count,
        "legend_item_count": legend_count,
        "evidence_bound": not hard_evidence_errors,
        "legend_consistent": (legend_count == 0) or (series_count == 0) or (legend_count == series_count),
        "exports": exports,
        "artifacts": artifacts,
    }
    if layout_issues is not None:
        qa["layout_issues"] = layout_issues
    (output_dir / "qa_report.json").write_text(json.dumps(qa, ensure_ascii=False, indent=2), encoding="utf-8")
    return qa
