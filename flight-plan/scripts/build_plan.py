#!/usr/bin/env python3
"""
Flight-plan report builder (bilingual).

Turns a small "plan" JSON into a single self-contained HTML file that a human
(or the pilot) can read at a glance before any work starts: the goals, what
success looks like, the outputs and outcomes, and the work broken into pieces
each sized by complexity (Low / Medium / High), plus an interactive dependency
graph.

The plan HTML is a *living document*. It always opens with a status banner:
red ("Not ready to execute — awaiting confirmation", with the open items
merged in) while anything is pending, green ("Ready to execute", with an
execution summary and the systems in scope — database, repo, etc.) once
everything is approved. During execution the pilot updates the same JSON —
checking off breakdown pieces (`checked`), filling each piece's `result`, and
adding a `mission` section that renders as a Mission report tab — and re-runs
this builder over the same output file so the one HTML always shows the
current state of the plan and its execution.

Localization
------------
Any human-authored text field may be a plain string OR a language map, e.g.
    "title": {"en": "Reconcile ledgers", "es": "Conciliar libros"}
A plain string is shown as-is in every language. The report renders a language
switch at the top right; clicking it swaps every string, label, graph node, and
popup live. Default languages are English and Spanish. To add or remove a
language, set a top-level "languages" list (e.g. ["en","es","fr"]), provide that
key in the text fields, and optionally supply chrome-label overrides under "ui".

By design this builder has no place for time estimates — sizing is relative
complexity only. Model assignments appear only inside the `mission` section,
which the pilot owns at execution time.

Usage:
    python build_plan.py plan.json [plan.html]
"""

import argparse
import html
import json
import sys
from datetime import datetime
from pathlib import Path

SIZE_LABELS = {"low": "Low", "medium": "Medium", "high": "High"}
SIZE_FILL = {"low": "#16a34a", "medium": "#d97706", "high": "#dc2626", "unknown": "#9ca3af"}
EDGE_COLORS = ["#2563eb", "#7c3aed", "#0891b2", "#db2777", "#d97706", "#16a34a"]

DEFAULT_LANGUAGES = ["en", "es"]

# Complexity size labels per language.
SIZE_I18N = {
    "low": {"en": "Low", "es": "Bajo"},
    "medium": {"en": "Medium", "es": "Medio"},
    "high": {"en": "High", "es": "Alto"},
}

# Execution status labels (used in the Mission report tab).
STATUS_I18N = {
    "planned": {"en": "Planned", "es": "Planificado"},
    "running": {"en": "Running", "es": "En curso"},
    "accepted": {"en": "Accepted", "es": "Aceptado"},
    "reiterated": {"en": "Re-iterated", "es": "Reiterado"},
    "escalated": {"en": "Escalated", "es": "Escalado"},
    "done": {"en": "Done", "es": "Hecho"},
    "blocked": {"en": "Blocked", "es": "Bloqueado"},
}

# Built-in chrome (UI) labels. Extra languages fall back to English unless the
# plan supplies overrides under a top-level "ui" key.
UI = {
    "en": {
        "generated": "Flight-plan · for execution by pilot · generated",
        "overall": "Overall complexity",
        "goals": "Goals",
        "success": "What success looks like",
        "scope": "Scope",
        "outputs": "Outputs",
        "outcomes": "Outcomes",
        "assumptions": "Assumptions",
        "awaiting_conf": "Awaiting confirmation",
        "breakdown": "Work breakdown",
        "dep_graph": "Dependency graph",
        "all_pieces": "All pieces",
        "legend_hint": "Arrows point from a piece to what depends on it. Click a piece for details.",
        "piece": "Piece",
        "complexity": "Complexity",
        "depends_on": "Depends on",
        "what_done": "What 'done' means",
        "sizing_note": "Complexity is relative sizing only — no schedule or duration is implied, and models are chosen by the pilot at execution.",
        "high_warn": "Overall complexity is High — the pilot should get an explicit go-ahead before executing.",
        "not_ready": "Not ready to execute — awaiting confirmation. The items below still need the requester's explicit sign-off before the pilot can build from this plan.",
        "ready": "Ready to execute — every open item has been confirmed. The pilot can start implementation.",
        "exec_summary": "Execution summary",
        "systems": "Systems in scope",
        "done_col": "Done",
        "result": "Result",
        "no_result": "No result yet — the pilot fills this in during execution.",
        "mission": "Mission report",
        "no_mission": "No mission recorded yet — the pilot adds this during execution.",
        "complexity_score": "Complexity score",
        "above85": "Above 85 — explicit confirmation required before proceeding.",
        "plan_models": "Plan & model assignments",
        "subtask": "Subtask",
        "model": "Model",
        "why_model": "Why this model",
        "status": "Status",
        "model_choice": "Model choice",
        "iterations": "Iterations",
        "final": "Final deliverable",
        "artifacts": "Artifacts",
        "who_did": "Who did what",
        "not_delivered": "Not delivered yet.",
        "no_goals": "No goals recorded.",
        "no_success": "No success criteria recorded.",
        "no_pieces": "No pieces recorded yet.",
        "none_immediately": "None — can start immediately",
        "no_detail": "No further detail.",
        "behavior": "Current vs New",
        "current_behavior": "Current behavior",
        "new_behavior": "New behavior (after this plan)",
        "no_behavior": "No behavior comparison provided.",
        "st_unchanged": "Unchanged",
        "st_new": "New",
        "st_changed": "Changed",
        "st_removed": "Removed",
        "before": "Before",
        "after": "After",
        "graph_hint": "Click any element for its full title and scope.",
        "state_label": "Change state",
        "scope_label": "Scope",
        "sequence": "End-to-end sequence",
        "sequence_sub": "How the whole process works, step by step.",
        "no_sequence": "No sequence recorded yet.",
        "flow_tag": "Flow",
        "role_label": "Role",
    },
    "es": {
        "generated": "Plan de vuelo · para ejecución por el piloto · generado",
        "overall": "Complejidad general",
        "goals": "Objetivos",
        "success": "Cómo se ve el éxito",
        "scope": "Alcance",
        "outputs": "Entregables",
        "outcomes": "Resultados",
        "assumptions": "Supuestos",
        "awaiting_conf": "Pendiente de confirmación",
        "breakdown": "Desglose del trabajo",
        "dep_graph": "Grafo de dependencias",
        "all_pieces": "Todas las piezas",
        "legend_hint": "Las flechas van de una pieza a lo que depende de ella. Haz clic en una pieza para ver detalles.",
        "piece": "Pieza",
        "complexity": "Complejidad",
        "depends_on": "Depende de",
        "what_done": "Qué significa “terminado”",
        "sizing_note": "La complejidad es solo un tamaño relativo — no implica cronograma ni duración, y el piloto elige los modelos en la ejecución.",
        "high_warn": "La complejidad general es Alta — el piloto debe obtener una aprobación explícita antes de ejecutar.",
        "not_ready": "No está listo para ejecutar — pendiente de confirmación. Los puntos siguientes aún necesitan la aprobación explícita del solicitante antes de que el piloto construya a partir de este plan.",
        "ready": "Listo para ejecutar — todos los puntos abiertos fueron confirmados. El piloto puede comenzar la implementación.",
        "exec_summary": "Resumen de ejecución",
        "systems": "Sistemas involucrados",
        "done_col": "Hecho",
        "result": "Resultado",
        "no_result": "Aún sin resultado — el piloto lo completa durante la ejecución.",
        "mission": "Informe de misión",
        "no_mission": "Aún no hay misión registrada — el piloto la agrega durante la ejecución.",
        "complexity_score": "Puntaje de complejidad",
        "above85": "Más de 85 — se requiere confirmación explícita antes de continuar.",
        "plan_models": "Plan y asignación de modelos",
        "subtask": "Subtarea",
        "model": "Modelo",
        "why_model": "Por qué este modelo",
        "status": "Estado",
        "model_choice": "Elección de modelo",
        "iterations": "Iteraciones",
        "final": "Entregable final",
        "artifacts": "Artefactos",
        "who_did": "Quién hizo qué",
        "not_delivered": "Aún no entregado.",
        "no_goals": "No se registraron objetivos.",
        "no_success": "No se registraron criterios de éxito.",
        "no_pieces": "Aún no se registraron piezas.",
        "none_immediately": "Ninguna — puede empezar de inmediato",
        "no_detail": "Sin más detalles.",
        "behavior": "Actual vs Nuevo",
        "current_behavior": "Comportamiento actual",
        "new_behavior": "Nuevo comportamiento (después de este plan)",
        "no_behavior": "No se proporcionó comparación de comportamiento.",
        "st_unchanged": "Sin cambios",
        "st_new": "Nuevo",
        "st_changed": "Cambiado",
        "st_removed": "Eliminado",
        "before": "Antes",
        "after": "Después",
        "graph_hint": "Haz clic en cualquier elemento para ver su título completo y alcance.",
        "state_label": "Estado del cambio",
        "scope_label": "Alcance",
        "sequence": "Secuencia de extremo a extremo",
        "sequence_sub": "Cómo funciona todo el proceso, paso a paso.",
        "no_sequence": "Aún no se registró la secuencia.",
        "flow_tag": "Flujo",
        "role_label": "Rol",
    },
}

STATE_FILL = {
    "unchanged": "#94a3b8",
    "new": "#16a34a",
    "changed": "#d97706",
    "removed": "#dc2626",
}


def esc(text):
    return html.escape(str(text)) if text is not None else ""


def as_list(value):
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return [v for v in value if v not in (None, "")]
    return [value]


def size_key(size):
    return str(size or "").strip().lower()


def get_languages(plan):
    langs = plan.get("languages")
    if isinstance(langs, list) and langs:
        return [str(l).strip().lower() for l in langs]
    return list(DEFAULT_LANGUAGES)


def lmap(languages, value):
    """Normalize a string-or-langmap into a full {lang: str} map."""
    if isinstance(value, dict):
        base = value.get("en")
        if base is None and value:
            base = next(iter(value.values()))
        base = "" if base is None else str(base)
        return {l: (str(value[l]) if value.get(l) is not None else base) for l in languages}
    s = "" if value is None else str(value)
    return {l: s for l in languages}


def ui_dict(plan, key):
    """Build a {lang: label} map for a chrome string, honoring plan['ui'] overrides."""
    langs = get_languages(plan)
    overrides = plan.get("ui", {}) or {}
    out = {}
    for l in langs:
        v = (overrides.get(l, {}) or {}).get(key)
        if v is None:
            v = UI.get(l, {}).get(key)
        if v is None:
            v = UI.get("en", {}).get(key, key)
        out[l] = v
    return out


def size_langmap(languages, size):
    key = size_key(size)
    if key in SIZE_I18N:
        return {l: SIZE_I18N[key].get(l, SIZE_I18N[key]["en"]) for l in languages}
    return {l: SIZE_LABELS.get(key, size or "—") for l in languages}


class Reg:
    """Registry of localizable tokens. Emits data-i18n elements and collects
    the per-language strings for the client-side language switch."""

    def __init__(self, languages):
        self.languages = languages
        self.d = {}
        self.n = 0

    def put_map(self, m):
        self.n += 1
        k = "t%d" % self.n
        self.d[k] = m
        return k

    def _default(self, m):
        return esc(m[self.languages[0]]).replace("\n", "<br>")

    def el(self, value, tag="span", cls=None):
        """Localizable element whose innerHTML is swapped on language change."""
        m = lmap(self.languages, value)
        k = self.put_map(m)
        c = f' class="{cls}"' if cls else ""
        return f'<{tag}{c} data-i18n="{k}">{self._default(m)}</{tag}>'

    def chrome(self, plan, key, tag="span", cls=None):
        m = ui_dict(plan, key)
        k = self.put_map(m)
        c = f' class="{cls}"' if cls else ""
        return f'<{tag}{c} data-i18n="{k}">{self._default(m)}</{tag}>'

    def svg_text(self, m):
        """Localizable SVG <text> content, swapped via textContent."""
        k = self.put_map(m)
        return k, esc(m[self.languages[0]])

    def wrap(self, value, cx, cy, line_h, chars, cls="ntitle"):
        """Localizable, word-wrapped SVG <text>. Renders tspans for the default
        language and carries data-* so the client re-wraps on language change.
        `cy` is the vertical center of the text block; lines are centered on it."""
        m = lmap(self.languages, value)
        k = self.put_map(m)
        lines = _wrap_lines(m[self.languages[0]], chars)
        start = cy - (len(lines) - 1) * line_h / 2.0
        tspans = "".join(
            f'<tspan x="{cx:.1f}" y="{start + i * line_h:.1f}">{esc(ln)}</tspan>'
            for i, ln in enumerate(lines)
        )
        return (
            f'<text class="{cls}" data-wrap="{k}" data-cx="{cx:.1f}" data-cy="{cy:.1f}" '
            f'data-lh="{line_h}" data-chars="{chars}">{tspans}</text>'
        )


# ---------------------------------------------------------------------------
# Dependency graph (self-contained inline SVG, GitKraken-style DAG)
# ---------------------------------------------------------------------------

def _wrap_lines(text, max_chars):
    """Greedy word-wrap into lines of at most `max_chars`. Long single words are
    hard-split. Never truncates — every character survives on some line."""
    words = str(text or "").split()
    if not words:
        return [""]
    lines, cur = [], ""
    for w in words:
        while len(w) > max_chars:
            if cur:
                lines.append(cur)
                cur = ""
            lines.append(w[:max_chars])
            w = w[max_chars:]
        if not cur:
            cur = w
        elif len(cur) + 1 + len(w) <= max_chars:
            cur += " " + w
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def _max_lines(values, langs, chars):
    """Worst-case line count for a set of langmaps across every language, so a
    node box is tall enough no matter which language is showing."""
    best = 1
    for v in values:
        m = lmap(langs, v)
        for l in langs:
            best = max(best, len(_wrap_lines(m[l], chars)))
    return best


def compute_layers(pieces):
    by_id, order = {}, []
    for i, p in enumerate(pieces):
        pid = str(p.get("id") or f"n{i}")
        if pid in by_id:
            pid = f"{pid}_{i}"
        by_id[pid] = p
        order.append(pid)
    deps = {
        pid: [str(d) for d in as_list(by_id[pid].get("depends_on")) if str(d) in by_id]
        for pid in order
    }
    layer, visiting = {}, set()

    def calc(pid):
        if pid in layer:
            return layer[pid]
        if pid in visiting:
            return 0
        visiting.add(pid)
        ds = deps[pid]
        layer[pid] = 0 if not ds else 1 + max(calc(d) for d in ds)
        visiting.discard(pid)
        return layer[pid]

    for pid in order:
        calc(pid)
    return order, by_id, deps, layer


# Node/graph geometry — generous so labels wrap onto several readable lines
# instead of being truncated, and the whole diagram reads at a glance.
G_NODE_W, G_GAP_X, G_GAP_Y, G_PAD, G_LH, G_CHARS = 260, 52, 104, 40, 19, 26
G_IDZONE, G_BOTTOM = 34, 16
F_NODE_W, F_GAP_X, F_GAP_Y, F_PAD, F_LH, F_CHARS = 260, 48, 96, 36, 19, 27
F_VPAD = 18


def _state_langmap(reg, plan, state):
    key = str(state or "unchanged").strip().lower()
    ui_key = {"unchanged": "st_unchanged", "new": "st_new",
              "changed": "st_changed", "removed": "st_removed"}.get(key, "st_unchanged")
    return ui_dict(plan, ui_key)


def render_graph(plan, reg, node_acc):
    """Dependency DAG for the work breakdown. Nodes are clickable (popup with
    full title + scope) and their labels wrap rather than truncate. Registers
    each node's popup data into node_acc keyed by pid."""
    pieces = plan.get("breakdown", []) or []
    if len(pieces) < 2:
        return ""
    langs = reg.languages
    order, by_id, deps, layer = compute_layers(pieces)
    layers = {}
    for pid in order:
        layers.setdefault(layer[pid], []).append(pid)
    max_layer = max(layers)

    max_lines = _max_lines([by_id[pid].get("title", "") for pid in order], langs, G_CHARS)
    node_h = G_IDZONE + max_lines * G_LH + G_BOTTOM

    widths = {l: len(ns) * G_NODE_W + (len(ns) - 1) * G_GAP_X for l, ns in layers.items()}
    canvas_w = G_PAD * 2 + max(widths.values())
    canvas_h = G_PAD * 2 + (max_layer + 1) * node_h + max_layer * G_GAP_Y

    pos = {}
    for l in range(max_layer + 1):
        ns = layers.get(l, [])
        start_x = (canvas_w - widths.get(l, 0)) / 2
        y = G_PAD + l * (node_h + G_GAP_Y)
        for i, pid in enumerate(ns):
            pos[pid] = (start_x + i * (G_NODE_W + G_GAP_X), y)

    edges = []
    for pid in order:
        cx, cy = pos[pid][0] + G_NODE_W / 2, pos[pid][1]
        for d in deps[pid]:
            px, py = pos[d][0] + G_NODE_W / 2, pos[d][1] + node_h
            color = EDGE_COLORS[order.index(d) % len(EDGE_COLORS)]
            mid = (py + cy) / 2
            path = f"M {px:.1f} {py:.1f} C {px:.1f} {mid:.1f}, {cx:.1f} {mid:.1f}, {cx:.1f} {cy:.1f}"
            edges.append(f'<path class="edge" d="{path}" stroke="{color}"/>')

    nodes = []
    title_cy = None
    for pid in order:
        x, y = pos[pid]
        p = by_id[pid]
        fill = SIZE_FILL.get(size_key(p.get("size")), SIZE_FILL["unknown"])
        tx = x + 46
        title_cy = y + G_IDZONE + (node_h - G_IDZONE - G_BOTTOM) / 2
        nodes.append(
            f'<g class="gnode" data-id="{esc(pid)}" tabindex="0" role="button">'
            f'<rect class="nodebox" x="{x:.1f}" y="{y:.1f}" rx="12" ry="12" width="{G_NODE_W}" height="{node_h:.1f}"/>'
            f'<circle cx="{x + 24:.1f}" cy="{y + 24:.1f}" r="9" fill="{fill}"/>'
            f'<text class="nid" x="{tx:.1f}" y="{y + 29:.1f}">{esc(p.get("id", ""))}</text>'
            + reg.wrap(p.get("title", ""), tx, title_cy, G_LH, G_CHARS)
            + "</g>"
        )
        node_acc[pid] = {
            "kind": "piece",
            "id": by_id[pid].get("id", ""),
            "title": lmap(langs, by_id[pid].get("title", "")),
            "size": size_langmap(langs, by_id[pid].get("size")),
            "depends_on": as_list(by_id[pid].get("depends_on")),
            "detail": lmap(langs, by_id[pid].get("detail", "")),
        }

    svg = (
        f'<div class="graph-wrap"><svg viewBox="0 0 {canvas_w:.0f} {canvas_h:.0f}" class="depgraph" '
        f'xmlns="http://www.w3.org/2000/svg" style="width:{canvas_w:.0f}px;max-width:100%">'
        + "".join(edges) + "".join(nodes) + "</svg></div>"
    )
    return svg


def render_flow(gid, steps, reg, plan, node_acc):
    """Render one behavior flow graph (nodes colored by change-state), with
    wrapped labels and clickable popups. '' if empty. gid namespaces node ids
    so 'before' and 'after' graphs never collide in the shared popup registry."""
    steps = steps or []
    if not steps:
        return ""
    langs = reg.languages
    order, by_id, deps, layer = compute_layers(steps)
    layers = {}
    for pid in order:
        layers.setdefault(layer[pid], []).append(pid)
    max_layer = max(layers)

    max_lines = _max_lines([by_id[pid].get("title", "") for pid in order], langs, F_CHARS)
    node_h = F_VPAD * 2 + max_lines * F_LH

    widths = {l: len(ns) * F_NODE_W + (len(ns) - 1) * F_GAP_X for l, ns in layers.items()}
    canvas_w = F_PAD * 2 + max(widths.values())
    canvas_h = F_PAD * 2 + (max_layer + 1) * node_h + max_layer * F_GAP_Y

    pos = {}
    for l in range(max_layer + 1):
        ns = layers.get(l, [])
        start_x = (canvas_w - widths.get(l, 0)) / 2
        y = F_PAD + l * (node_h + F_GAP_Y)
        for i, pid in enumerate(ns):
            pos[pid] = (start_x + i * (F_NODE_W + F_GAP_X), y)

    edges = []
    for pid in order:
        cx, cy = pos[pid][0] + F_NODE_W / 2, pos[pid][1]
        for d in deps[pid]:
            px, py = pos[d][0] + F_NODE_W / 2, pos[d][1] + node_h
            mid = (py + cy) / 2
            path = f"M {px:.1f} {py:.1f} C {px:.1f} {mid:.1f}, {cx:.1f} {mid:.1f}, {cx:.1f} {cy:.1f}"
            edges.append(f'<path class="edge" d="{path}" stroke="#94a3b8"/>')

    nodes = []
    for pid in order:
        x, y = pos[pid]
        s = by_id[pid]
        state = str(s.get("state", "unchanged")).strip().lower()
        fill = STATE_FILL.get(state, STATE_FILL["unchanged"])
        did = f"{gid}:{pid}"
        tx = x + 40
        nodes.append(
            f'<g class="gnode fnode" data-id="{esc(did)}" tabindex="0" role="button">'
            f'<rect class="nodebox" x="{x:.1f}" y="{y:.1f}" rx="11" ry="11" width="{F_NODE_W}" height="{node_h:.1f}"/>'
            f'<circle cx="{x + 22:.1f}" cy="{y + node_h / 2:.1f}" r="8" fill="{fill}"/>'
            + reg.wrap(s.get("title", ""), tx, y + node_h / 2, F_LH, F_CHARS)
            + "</g>"
        )
        node_acc[did] = {
            "kind": "flow",
            "id": s.get("id", ""),
            "title": lmap(langs, s.get("title", "")),
            "state": _state_langmap(reg, plan, state),
            "detail": lmap(langs, s.get("detail", s.get("scope", ""))),
        }
    return (
        f'<div class="graph-wrap"><svg viewBox="0 0 {canvas_w:.0f} {canvas_h:.0f}" class="depgraph flow" '
        f'xmlns="http://www.w3.org/2000/svg" style="width:{canvas_w:.0f}px;max-width:100%">'
        + "".join(edges) + "".join(nodes) + "</svg></div>"
    )


# Sequence-diagram geometry.
SQ_PART_W, SQ_COL_GAP, SQ_PAD, SQ_LH, SQ_HEAD_H = 190, 236, 40, 17, 50
SQ_PART_CHARS = 24
SQ_MSG_CHARS = 30
SQ_ROW_BASE, SQ_ROW_LABEL_PAD = 40, 14
SQ_SELF_W, SQ_SELF_H = 46, 30


def _seq_arrow(x1, y, x2, dashed, color):
    """A horizontal message arrow from x1 to x2 at height y, with a triangle
    head at the x2 end pointing in the direction of travel."""
    d = 1 if x2 >= x1 else -1
    tip = x2 - d * 1
    dash = ' stroke-dasharray="6 5"' if dashed else ""
    head = (f'{tip:.1f},{y:.1f} {tip - d * 11:.1f},{y - 6:.1f} {tip - d * 11:.1f},{y + 6:.1f}')
    return (
        f'<line x1="{x1:.1f}" y1="{y:.1f}" x2="{x2 - d * 9:.1f}" y2="{y:.1f}" '
        f'stroke="{color}" stroke-width="2"{dash}/>'
        f'<polygon points="{head}" fill="{color}"/>'
    )


def render_sequence(plan, reg, node_acc):
    """Self-contained UML-style sequence diagram of the whole end-to-end process:
    participant boxes with lifelines and ordered messages (call / return / self /
    note). Participant boxes are clickable (popup with full label + role/scope),
    and every label wraps rather than truncating. '' if no participants."""
    seq = plan.get("sequence", {}) or {}
    raw_parts = seq.get("participants") or []
    messages = seq.get("messages") or []
    if not raw_parts:
        return ""
    langs = reg.languages

    # Normalize participants to {id, label}.
    parts_norm, pid_index = [], {}
    for i, p in enumerate(raw_parts):
        if isinstance(p, dict):
            pid = str(p.get("id") or f"p{i}")
            label = p.get("label", p.get("name", pid))
            detail = p.get("detail", p.get("scope", ""))
        else:
            pid = str(p)
            label, detail = p, ""
        if pid in pid_index:
            pid = f"{pid}_{i}"
        pid_index[pid] = len(parts_norm)
        parts_norm.append({"id": pid, "label": label, "detail": detail})

    n = len(parts_norm)
    head_lines = _max_lines([p["label"] for p in parts_norm], langs, SQ_PART_CHARS)
    part_h = 18 + head_lines * SQ_LH
    xs = [SQ_PAD + SQ_PART_W / 2 + i * SQ_COL_GAP for i in range(n)]

    # Pre-measure each message row height (labels can wrap; notes are boxes).
    def _mk(m):
        kind = str(m.get("kind", "")).strip().lower()
        frm, to = str(m.get("from", "")), str(m.get("to", ""))
        if not kind:
            kind = "self" if frm and frm == to else "note" if not (frm and to) else "call"
        return kind, frm, to

    rows = []
    for m in messages:
        kind, frm, to = _mk(m)
        lines = _max_lines([m.get("label", "")], langs, SQ_MSG_CHARS)
        if kind == "note":
            h = 20 + lines * SQ_LH + 16
        elif kind == "self":
            h = max(SQ_SELF_H + 16, SQ_ROW_BASE) + (lines - 1) * SQ_LH
        else:
            h = SQ_ROW_BASE + SQ_ROW_LABEL_PAD + (lines - 1) * SQ_LH
        rows.append((m, kind, frm, to, lines, h))

    top = SQ_PAD + part_h
    y = top + 24
    body = []
    for m, kind, frm, to, lines, h in rows:
        color_call, color_ret = "var(--accent)", "var(--muted)"
        if kind == "note":
            # Centered note box over the referenced participants (or all).
            ids = [i for i in (frm, to) if i in pid_index]
            if ids:
                cxs = [xs[pid_index[i]] for i in ids]
                cx = (min(cxs) + max(cxs)) / 2
            else:
                cx = (xs[0] + xs[-1]) / 2
            bw = max(150, SQ_MSG_CHARS * 7)
            bh = lines * SQ_LH + 16
            by = y
            body.append(
                f'<rect class="seq-note" x="{cx - bw / 2:.1f}" y="{by:.1f}" width="{bw:.1f}" '
                f'height="{bh:.1f}" rx="6" ry="6"/>'
                + reg.wrap(m.get("label", ""), cx, by + bh / 2, SQ_LH, int(bw / 7.2), "seq-note-tx")
            )
            y += h
            continue

        fi = pid_index.get(frm, 0)
        ti = pid_index.get(to, fi)
        yline = y + (lines - 1) * SQ_LH + 6
        if kind == "self" or fi == ti:
            x0 = xs[fi]
            body.append(
                f'<path class="seq-self" d="M {x0:.1f} {yline:.1f} h {SQ_SELF_W} '
                f'v {SQ_SELF_H} h -{SQ_SELF_W}" fill="none" stroke="var(--accent)" stroke-width="2"/>'
                + _seq_arrow(x0 + SQ_SELF_W, yline + SQ_SELF_H, x0, False, "var(--accent)")
                + reg.wrap(m.get("label", ""), x0 + SQ_SELF_W + 12, yline + SQ_SELF_H / 2, SQ_LH,
                          SQ_MSG_CHARS, "seq-msg seq-msg-left")
            )
        else:
            x1, x2 = xs[fi], xs[ti]
            dashed = kind == "return"
            color = color_ret if dashed else color_call
            body.append(_seq_arrow(x1, yline, x2, dashed, color))
            lx = (x1 + x2) / 2
            body.append(reg.wrap(m.get("label", ""), lx, yline - 10 - (lines - 1) * SQ_LH / 2,
                                 SQ_LH, SQ_MSG_CHARS, "seq-msg"))
        y += h

    canvas_h = y + SQ_PAD
    canvas_w = SQ_PAD * 2 + SQ_PART_W + (n - 1) * SQ_COL_GAP + SQ_SELF_W + 24

    # Lifelines + participant boxes (drawn last so boxes sit on top).
    life = []
    boxes = []
    for i, p in enumerate(parts_norm):
        cx = xs[i]
        life.append(
            f'<line class="seq-life" x1="{cx:.1f}" y1="{SQ_PAD + part_h:.1f}" '
            f'x2="{cx:.1f}" y2="{canvas_h - SQ_PAD + 6:.1f}"/>'
        )
        bx = cx - SQ_PART_W / 2
        did = f"seq:{p['id']}"
        boxes.append(
            f'<g class="gnode seqpart" data-id="{esc(did)}" tabindex="0" role="button">'
            f'<rect class="nodebox" x="{bx:.1f}" y="{SQ_PAD:.1f}" rx="10" ry="10" '
            f'width="{SQ_PART_W}" height="{part_h:.1f}"/>'
            + reg.wrap(p["label"], cx, SQ_PAD + part_h / 2, SQ_LH, SQ_PART_CHARS, "ntitle seq-part-tx")
            + "</g>"
        )
        node_acc[did] = {
            "kind": "participant",
            "id": "",
            "title": lmap(langs, p["label"]),
            "detail": lmap(langs, p["detail"]),
        }

    return (
        f'<div class="graph-wrap"><svg viewBox="0 0 {canvas_w:.0f} {canvas_h:.0f}" class="depgraph seq" '
        f'xmlns="http://www.w3.org/2000/svg" style="width:{canvas_w:.0f}px;max-width:100%">'
        + "".join(life) + "".join(body) + "".join(boxes) + "</svg></div>"
    )


def render_behavior(plan, reg, node_acc):
    """Diagram section: the 'Current vs New' behavior comparison (stacked
    Before/After groups) plus an always-present end-to-end sequence diagram of
    how the whole process works."""
    behavior = plan.get("behavior", {}) or {}
    current = render_flow("before", (behavior.get("current", {}) or {}).get("steps"), reg, plan, node_acc)
    new = render_flow("after", (behavior.get("new", {}) or {}).get("steps"), reg, plan, node_acc)
    sequence = render_sequence(plan, reg, node_acc)

    parts = ['<section class="card"><h2>' + reg.chrome(plan, "behavior") + "</h2>"]

    if current or new:
        parts.append(
            '<div class="legend">'
            '<span class="lg"><i class="dot st-unchanged"></i>' + reg.chrome(plan, "st_unchanged") + "</span>"
            '<span class="lg"><i class="dot st-new"></i>' + reg.chrome(plan, "st_new") + "</span>"
            '<span class="lg"><i class="dot st-changed"></i>' + reg.chrome(plan, "st_changed") + "</span>"
            '<span class="lg"><i class="dot st-removed"></i>' + reg.chrome(plan, "st_removed") + "</span>"
            '<span class="lg muted">' + reg.chrome(plan, "graph_hint") + "</span>"
            "</div>"
        )
        parts.append(
            '<div class="ba-group before"><div class="ba-head">'
            '<span class="ba-tag before">' + reg.chrome(plan, "before") + "</span>"
            '<h3>' + reg.chrome(plan, "current_behavior") + "</h3></div>"
            + (current or '<p class="muted">—</p>') + "</div>"
        )
        parts.append(
            '<div class="ba-group after"><div class="ba-head">'
            '<span class="ba-tag after">' + reg.chrome(plan, "after") + "</span>"
            '<h3>' + reg.chrome(plan, "new_behavior") + "</h3></div>"
            + (new or '<p class="muted">—</p>') + "</div>"
        )
    else:
        parts.append('<p class="muted">' + reg.chrome(plan, "no_behavior") + "</p>")

    # End-to-end sequence — always present.
    seq_body = sequence or ('<p class="muted">' + reg.chrome(plan, "no_sequence") + "</p>")
    parts.append(
        '<div class="ba-group seq"><div class="ba-head">'
        '<span class="ba-tag seq">' + reg.chrome(plan, "flow_tag") + "</span>"
        '<h3>' + reg.chrome(plan, "sequence") + "</h3></div>"
        '<p class="muted seq-sub">' + reg.chrome(plan, "sequence_sub") + "</p>"
        + seq_body + "</div>"
    )
    parts.append("</section>")
    return "".join(parts)


# ---------------------------------------------------------------------------
# Section renderers  (each takes (plan, reg) and renders once, bilingually)
# ---------------------------------------------------------------------------

def render_overview(plan, reg):
    goals = as_list(plan.get("goals"))
    success = as_list(plan.get("success"))
    parts = ['<section class="card">']
    parts.append("<h2>" + reg.chrome(plan, "goals") + "</h2>")
    parts.append(_ul(reg, goals) if goals else '<p class="muted">' + reg.chrome(plan, "no_goals") + "</p>")
    parts.append("</section>")

    parts.append('<section class="card">')
    parts.append("<h2>" + reg.chrome(plan, "success") + "</h2>")
    parts.append(_ul(reg, success) if success else '<p class="muted">' + reg.chrome(plan, "no_success") + "</p>")
    parts.append("</section>")
    return "".join(parts)


def render_scope(plan, reg):
    scope = plan.get("scope", {}) or {}
    parts = ['<section class="card">', "<h2>" + reg.chrome(plan, "scope") + "</h2>"]
    if scope.get("summary"):
        parts.append(reg.el(scope["summary"], "p"))

    outputs = as_list(scope.get("outputs"))
    outcomes = as_list(scope.get("outcomes"))
    if outputs or outcomes:
        parts.append('<div class="two-col">')
        if outputs:
            parts.append("<div><h3>" + reg.chrome(plan, "outputs") + "</h3>" + _ul(reg, outputs) + "</div>")
        if outcomes:
            parts.append("<div><h3>" + reg.chrome(plan, "outcomes") + "</h3>" + _ul(reg, outcomes) + "</div>")
        parts.append("</div>")

    assumptions = as_list(scope.get("assumptions"))
    if assumptions:
        parts.append("<h3>" + reg.chrome(plan, "assumptions") + "</h3>" + _ul(reg, assumptions))
    parts.append("</section>")
    return "".join(parts)


def _ul(reg, items):
    items = as_list(items)
    if not items:
        return ""
    return "<ul>" + "".join(reg.el(i, "li") for i in items) + "</ul>"


def render_breakdown(plan, reg, graph_html=""):
    pieces = plan.get("breakdown", []) or []
    if not pieces:
        return '<section class="card"><h2>' + reg.chrome(plan, "breakdown") + '</h2><p class="muted">' + reg.chrome(plan, "no_pieces") + "</p></section>"

    graph_block = ""
    if graph_html:
        graph_block = (
            "<h3>" + reg.chrome(plan, "dep_graph") + "</h3>"
            '<div class="legend">'
            '<span class="lg"><i class="dot size-low"></i>' + reg.el(SIZE_I18N["low"]) + "</span>"
            '<span class="lg"><i class="dot size-medium"></i>' + reg.el(SIZE_I18N["medium"]) + "</span>"
            '<span class="lg"><i class="dot size-high"></i>' + reg.el(SIZE_I18N["high"]) + "</span>"
            '<span class="lg muted">' + reg.chrome(plan, "legend_hint") + "</span>"
            "</div>" + graph_html + '<h3 class="after-graph">' + reg.chrome(plan, "all_pieces") + "</h3>"
        )

    has_detail = any(p.get("detail") for p in pieces)
    n_cols = 5 + (1 if has_detail else 0)
    rows = []
    for p in pieces:
        deps = ", ".join(esc(d) for d in as_list(p.get("depends_on"))) or "—"
        detail_cell = ""
        if has_detail:
            d = p.get("detail")
            detail_cell = f'<td class="muted">{reg.el(d)}</td>' if d else "<td></td>"
        checked = " checked" if p.get("checked") else ""
        rows.append(
            f'<tr class="piece-row{" is-done" if checked else ""}">'
            f'<td class="chk"><input type="checkbox" disabled{checked} '
            f'aria-label="{esc(p.get("id", ""))} done"></td>'
            f'<td class="task-id">{esc(p.get("id", ""))}</td>'
            f"<td>{reg.el(p.get('title', ''))}</td>"
            f"<td>{_size_badge(reg, p.get('size'))}</td>"
            f'<td class="deps">{deps}</td>'
            f"{detail_cell}"
            "</tr>"
        )
        result = p.get("result")
        result_body = (
            reg.el(result, "div", "result-body")
            if result
            else '<div class="result-body muted">' + reg.chrome(plan, "no_result") + "</div>"
        )
        rows.append(
            f'<tr class="result-row"><td colspan="{n_cols}">'
            "<details><summary>" + reg.chrome(plan, "result") + "</summary>"
            + result_body + "</details></td></tr>"
        )
    detail_head = "<th>" + reg.chrome(plan, "what_done") + "</th>" if has_detail else ""
    return (
        '<section class="card"><h2>' + reg.chrome(plan, "breakdown") + "</h2>"
        + graph_block
        + '<table class="plan"><thead><tr>'
        '<th class="chk">' + reg.chrome(plan, "done_col") + "</th>"
        "<th>#</th><th>" + reg.chrome(plan, "piece") + "</th><th>" + reg.chrome(plan, "complexity")
        + "</th><th>" + reg.chrome(plan, "depends_on") + "</th>"
        + detail_head + "</tr></thead><tbody>" + "".join(rows) + "</tbody></table>"
        '<p class="muted note">' + reg.chrome(plan, "sizing_note") + "</p></section>"
    )


def _size_badge(reg, size):
    key = size_key(size)
    cls = key if key in SIZE_I18N else "unknown"
    return '<span class="badge size-' + esc(cls) + '">' + reg.el(size_langmap(reg.languages, size)) + "</span>"


def render_status_banner(plan, reg):
    """Top-of-page execution status. Red while any confirmation is pending
    (open questions merged into the banner); green with the execution summary
    and the systems in scope once everything is approved."""
    parts = []
    if is_pending(plan):
        parts.append('<div class="report-banner">' + reg.chrome(plan, "not_ready"))
        questions = as_list((plan.get("scope", {}) or {}).get("open_questions"))
        if questions:
            parts.append(_ul(reg, questions))
        parts.append("</div>")
    else:
        execution = plan.get("execution", {}) or {}
        parts.append('<div class="report-banner ready">' + reg.chrome(plan, "ready"))
        summary = execution.get("summary") or (plan.get("scope", {}) or {}).get("summary")
        if summary:
            parts.append('<div class="exec-summary"><h3>' + reg.chrome(plan, "exec_summary")
                         + "</h3>" + reg.el(summary, "p") + "</div>")
        systems = as_list(execution.get("systems"))
        if systems:
            chips = []
            for s in systems:
                if isinstance(s, dict):
                    name = esc(s.get("name", ""))
                    kind = reg.el(s.get("kind", "")) if s.get("kind") else ""
                    detail = reg.el(s.get("detail", ""), "span", "sys-detail") if s.get("detail") else ""
                    chips.append(f'<span class="sys-chip"><strong>{name}</strong>{kind}{detail}</span>')
                else:
                    chips.append(f'<span class="sys-chip"><strong>{esc(s)}</strong></span>')
            parts.append('<div class="exec-systems"><h3>' + reg.chrome(plan, "systems")
                         + '</h3><div class="sys-chips">' + "".join(chips) + "</div></div>")
        parts.append("</div>")
    if size_key(plan.get("complexity")) == "high":
        parts.append('<div class="callout warn banner-warn">' + reg.chrome(plan, "high_warn") + "</div>")
    return "".join(parts)


def _status_badge(reg, status):
    key = str(status or "planned").strip().lower()
    m = STATUS_I18N.get(key, {l: (str(status or "")).title() for l in reg.languages})
    return '<span class="badge status-' + esc(key) + '">' + reg.el(m) + "</span>"


def _model_chip(model):
    if not model:
        return ""
    slug = str(model).strip().lower().split()[0]
    return f'<span class="chip model-{esc(slug)}">{esc(model)}</span>'


def _score_class(score):
    try:
        s = float(score)
    except (TypeError, ValueError):
        return "score-unknown"
    if s > 85:
        return "score-critical"
    if s > 70:
        return "score-high"
    if s > 40:
        return "score-medium"
    return "score-low"


def render_mission(plan, reg):
    """The pilot's execution record, rendered as the Mission report tab of the
    same plan document. Returns None when no mission has been recorded yet."""
    mission = plan.get("mission") or {}
    if not mission:
        return None
    parts = []

    complexity = mission.get("complexity", {}) or {}
    score = complexity.get("score")
    rationale = complexity.get("rationale", "")
    if score is not None or rationale:
        parts.append('<section class="card"><h2>' + reg.chrome(plan, "complexity_score") + "</h2>")
        parts.append('<div class="complexity-row">')
        if score is not None:
            parts.append(
                f'<div class="score-badge {_score_class(score)}">'
                f'<span class="score-num">{esc(score)}</span><span class="score-max">/100</span></div>'
            )
        if rationale:
            parts.append('<div class="score-note">' + reg.el(rationale, "p") + "</div>")
        parts.append("</div>")
        try:
            if float(score) > 85:
                parts.append('<div class="callout danger">' + reg.chrome(plan, "above85") + "</div>")
        except (TypeError, ValueError):
            pass
        parts.append("</section>")

    tasks = mission.get("plan", []) or []
    if tasks:
        rows = []
        for t in tasks:
            rows.append(
                "<tr>"
                f'<td class="task-id">{esc(t.get("id", ""))}</td>'
                f"<td>{reg.el(t.get('title', ''))}</td>"
                f"<td>{_model_chip(t.get('model'))}</td>"
                f'<td class="deps">{reg.el(t.get("rationale", ""))}</td>'
                f"<td>{_status_badge(reg, t.get('status'))}</td>"
                "</tr>"
            )
        parts.append(
            '<section class="card"><h2>' + reg.chrome(plan, "plan_models") + "</h2>"
            '<table class="plan"><thead><tr>'
            "<th>#</th><th>" + reg.chrome(plan, "subtask") + "</th><th>" + reg.chrome(plan, "model")
            + "</th><th>" + reg.chrome(plan, "why_model") + "</th><th>" + reg.chrome(plan, "status") + "</th>"
            "</tr></thead><tbody>" + "".join(rows) + "</tbody></table></section>"
        )
        for t in tasks:
            card = ['<section class="card subagent">']
            card.append(
                '<div class="subagent-head">'
                f'<h2><span class="task-id">{esc(t.get("id", ""))}</span> {reg.el(t.get("title", ""))}</h2>'
                f'<div>{_model_chip(t.get("model"))} {_status_badge(reg, t.get("status"))}</div>'
                "</div>"
            )
            if t.get("rationale"):
                card.append('<p class="muted">' + reg.chrome(plan, "model_choice") + ": " + reg.el(t["rationale"]) + "</p>")
            if t.get("result"):
                card.append("<h3>" + reg.chrome(plan, "result") + "</h3>" + reg.el(t["result"], "p"))
            if t.get("detail"):
                card.append("<details><summary>" + reg.chrome(plan, "what_done") + "</summary>" + reg.el(t["detail"], "p") + "</details>")
            iterations = t.get("iterations", []) or []
            if iterations:
                card.append("<h3>" + reg.chrome(plan, "iterations") + '</h3><ol class="iterations">')
                for it in iterations:
                    model = _model_chip(it.get("model"))
                    outcome = _status_badge(reg, it.get("outcome"))
                    notes = reg.el(it.get("notes", "")) if it.get("notes") else ""
                    card.append(f"<li>{model} {outcome}{(' — ' + notes) if notes else ''}</li>")
                card.append("</ol>")
            card.append("</section>")
            parts.append("".join(card))

    final = mission.get("final", {}) or {}
    parts.append('<section class="card"><h2>' + reg.chrome(plan, "final") + "</h2>")
    if not final:
        parts.append('<p class="muted">' + reg.chrome(plan, "not_delivered") + "</p>")
    else:
        if final.get("summary"):
            parts.append(reg.el(final["summary"], "p"))
        deliverables = as_list(final.get("deliverables"))
        if deliverables:
            parts.append("<h3>" + reg.chrome(plan, "artifacts") + "</h3>" + _ul(reg, deliverables))
        credits = final.get("model_credits", []) or []
        if credits:
            parts.append("<h3>" + reg.chrome(plan, "who_did") + "</h3><ul>")
            for c in credits:
                parts.append(f'<li>{reg.el(c.get("part", ""))} — {_model_chip(c.get("model"))}</li>')
            parts.append("</ul>")
    parts.append("</section>")
    return "".join(parts)


# ---------------------------------------------------------------------------
# Layout + assembly
# ---------------------------------------------------------------------------

def wants_tabs(plan):
    layout = (plan.get("layout") or "auto").lower()
    if layout == "tabs":
        return True
    if layout == "single":
        return False
    behavior = plan.get("behavior", {}) or {}
    has_behavior = bool((behavior.get("current", {}) or {}).get("steps") or (behavior.get("new", {}) or {}).get("steps"))
    has_seq = bool((plan.get("sequence", {}) or {}).get("participants"))
    pieces = plan.get("breakdown", []) or []
    return bool(plan.get("mission")) or has_behavior or has_seq or len(pieces) >= 4 or size_key(plan.get("complexity")) == "high"


def is_pending(plan):
    if plan.get("awaiting_approval") is True:
        return True
    scope = plan.get("scope", {}) or {}
    return bool(as_list(scope.get("open_questions")))


def lang_switch_html(languages):
    btns = []
    for i, l in enumerate(languages):
        active = " active" if i == 0 else ""
        btns.append(f'<button class="lang-btn{active}" data-lang="{esc(l)}">{esc(l.upper())}</button>')
    return '<div class="lang-switch">' + "".join(btns) + "</div>"


THEME_TOGGLE_HTML = (
    '<button class="theme-btn" id="theme-toggle" type="button" '
    'aria-label="Toggle dark mode" title="Toggle dark / light">'
    '<span class="theme-ico" aria-hidden="true"></span></button>'
)


def popup_labels(plan):
    langs = get_languages(plan)
    keys = {"complexity": "complexity", "depends": "depends_on", "none": "none_immediately",
            "nodetail": "no_detail", "state": "state_label", "scope": "scope_label"}
    out = {}
    for l in langs:
        out[l] = {short: ui_dict(plan, full)[l] for short, full in keys.items()}
    return out


def build_html(plan):
    languages = get_languages(plan)
    reg = Reg(languages)

    title_map = lmap(languages, plan.get("title", "Flight-plan"))
    title_default = esc(title_map[languages[0]])
    title_key = reg.put_map(title_map)
    generated = datetime.now().strftime("%Y-%m-%d %H:%M")

    banner = render_status_banner(plan, reg)

    complexity_pill = ""
    if plan.get("complexity"):
        complexity_pill = (
            '<span class="overall size-' + esc(size_key(plan.get("complexity"))) + '">'
            + reg.chrome(plan, "overall") + ": " + reg.el(size_langmap(languages, plan.get("complexity")))
            + "</span>"
        )

    node_data = {}
    graph_html = render_graph(plan, reg, node_data)

    sections = [
        ("overview", render_overview(plan, reg)),
        ("behavior", render_behavior(plan, reg, node_data)),
        ("scope", render_scope(plan, reg)),
        ("breakdown", render_breakdown(plan, reg, graph_html)),
    ]
    tab_labels = ["goals", "behavior", "scope", "breakdown"]

    mission_html = render_mission(plan, reg)
    if mission_html:
        sections.append(("mission", mission_html))
        tab_labels.append("mission")

    if wants_tabs(plan):
        tab_buttons = "".join(
            f'<button class="tab-btn{" active" if i == 0 else ""}" data-tab="{sid}">'
            + reg.chrome(plan, tab_labels[i]) + "</button>"
            for i, (sid, _) in enumerate(sections)
        )
        tab_panels = "".join(
            f'<div class="tab-panel{" active" if i == 0 else ""}" id="tab-{sid}">{content}</div>'
            for i, (sid, content) in enumerate(sections)
        )
        body = f'<nav class="tabs">{tab_buttons}</nav><div class="tab-panels">{tab_panels}</div>'
        tab_script = (
            "<script>document.querySelectorAll('.tab-btn').forEach(function(b){"
            "b.addEventListener('click',function(){"
            "document.querySelectorAll('.tab-btn').forEach(function(x){x.classList.remove('active');});"
            "document.querySelectorAll('.tab-panel').forEach(function(x){x.classList.remove('active');});"
            "b.classList.add('active');"
            "document.getElementById('tab-'+b.dataset.tab).classList.add('active');"
            "});});</script>"
        )
    else:
        body = "".join(content for _, content in sections)
        tab_script = ""

    modal_html = MODAL_HTML if node_data else ""

    trans_json = json.dumps(reg.d, ensure_ascii=False).replace("</", "<\\/")
    langs_json = json.dumps(languages)
    switch_script = SWITCH_JS_TEMPLATE.replace("__TRANS__", trans_json).replace("__LANGS__", langs_json)

    graph_js = ""
    if node_data:
        nodes_json = json.dumps(node_data, ensure_ascii=False).replace("</", "<\\/")
        labels_json = json.dumps(popup_labels(plan), ensure_ascii=False).replace("</", "<\\/")
        graph_js = GRAPH_JS_TEMPLATE.replace("__NODES__", nodes_json).replace("__POPUP_LABELS__", labels_json)

    script = switch_script + tab_script + graph_js + THEME_JS

    controls = '<div class="controls">' + THEME_TOGGLE_HTML + lang_switch_html(languages) + "</div>"

    return PAGE_TEMPLATE.format(
        lang=esc(languages[0]),
        title=title_default,
        title_key=title_key,
        generated=esc(generated),
        controls=controls,
        header_extra=complexity_pill,
        body=banner + body + modal_html,
        script=script,
        css=CSS,
    )


CSS = """
:root{
  --bg:#f6f7f9; --panel:#ffffff; --ink:#1f2328; --muted:#6b7280;
  --line:#e5e7eb; --accent:#2563eb; --hover:#f0f2f5; --node:#ffffff;
  --low:#16a34a; --medium:#d97706; --high:#dc2626;
}
html[data-theme="dark"]{
  --bg:#0e1116; --panel:#161b22; --ink:#e6edf3; --muted:#98a1ad;
  --line:#2a313c; --accent:#4c8dff; --hover:#212936; --node:#1b212b;
}
*{box-sizing:border-box;}
body{margin:0;background:var(--bg);color:var(--ink);
  font:16px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;}
.wrap{max-width:1920px;margin:0 auto;padding:32px 40px 64px;position:relative;}
header.report{margin-bottom:20px;padding-right:160px;}
header.report h1{font-size:26px;margin:0 0 4px;letter-spacing:-0.01em;}
header.report .gen{color:var(--muted);font-size:13px;}
.overall{display:inline-block;margin-top:10px;font-size:13px;font-weight:700;
  padding:4px 12px;border-radius:999px;color:#fff;}
.controls{position:absolute;top:32px;right:40px;display:flex;gap:8px;align-items:center;}
.lang-switch{display:flex;gap:2px;
  border:1px solid var(--line);border-radius:8px;overflow:hidden;background:var(--panel);}
.lang-btn{border:none;background:var(--panel);color:var(--muted);font-size:12px;font-weight:700;
  padding:6px 11px;cursor:pointer;}
.lang-btn:hover{background:var(--hover);color:var(--ink);}
.lang-btn.active{background:var(--accent);color:#fff;}
.theme-btn{border:1px solid var(--line);background:var(--panel);color:var(--muted);
  border-radius:8px;width:34px;height:31px;cursor:pointer;font-size:15px;line-height:1;
  display:inline-flex;align-items:center;justify-content:center;padding:0;}
.theme-btn:hover{background:var(--hover);color:var(--ink);}
.card{background:var(--panel);border:1px solid var(--line);border-radius:12px;
  padding:20px 22px;margin:16px 0;}
.card h2{font-size:18px;margin:0 0 12px;}
.card h3{font-size:13px;text-transform:uppercase;letter-spacing:0.05em;
  color:var(--muted);margin:18px 0 6px;}
.card p{margin:8px 0;}
.muted{color:var(--muted);}
.note{font-size:13px;margin-top:12px;}
ul,ol{margin:6px 0;padding-left:20px;}
li{margin:3px 0;}
.two-col{display:grid;grid-template-columns:1fr 1fr;gap:20px;}
@media(max-width:620px){.two-col{grid-template-columns:1fr;}}
.badge{display:inline-block;font-size:12px;font-weight:600;padding:2px 10px;
  border-radius:999px;white-space:nowrap;color:#fff;}
.size-low{background:var(--low);} .size-medium{background:var(--medium);}
.size-high{background:var(--high);} .size-unknown{background:#9ca3af;}
.report-banner{background:#fde8e8;border:1px solid #f4c2c2;color:#9b1c1c;
  border-radius:12px;padding:14px 18px;margin:0 0 16px;font-weight:600;
  font-size:14px;line-height:1.45;}
.report-banner::before{content:"\\26A0";margin-right:8px;font-size:16px;}
.report-banner ul{margin:10px 0 2px;font-weight:500;}
.report-banner.ready{background:#e7f6ec;border-color:#b7e3c5;color:#137a3a;}
.report-banner.ready::before{content:"\\2713";}
.report-banner.ready h3{font-size:12px;text-transform:uppercase;letter-spacing:0.05em;
  color:#0f5c2c;margin:12px 0 4px;}
.report-banner.ready .exec-summary p{margin:2px 0;font-weight:500;color:#14532d;}
.sys-chips{display:flex;gap:8px;flex-wrap:wrap;margin-top:4px;}
.sys-chip{display:inline-flex;align-items:baseline;gap:6px;background:#fff;
  border:1px solid #b7e3c5;border-radius:8px;padding:4px 10px;font-size:13px;
  font-weight:500;color:#14532d;}
.sys-chip strong{font-weight:700;}
.sys-detail{color:#3f6212;font-weight:400;font-size:12px;}
.banner-warn{margin:0 0 16px;}
table.plan th.chk,table.plan td.chk{width:40px;text-align:center;}
td.chk input{width:17px;height:17px;accent-color:#16a34a;}
tr.is-done td{color:var(--muted);}
tr.is-done .task-id{color:#16a34a;}
tr.piece-row td{border-bottom:none;}
tr.result-row td{padding:0 8px 10px 48px;border-bottom:1px solid var(--line);}
tr.result-row:last-child td{border-bottom:none;}
tr.result-row details{margin:0;}
tr.result-row summary{cursor:pointer;color:var(--accent);font-size:13px;font-weight:600;}
.result-body{margin:6px 0 2px;font-size:14px;}
.badge.status-planned{background:#eef2f7;color:#4b5563;}
.badge.status-running{background:#e0edff;color:#1d4ed8;}
.badge.status-accepted,.badge.status-done{background:#e7f6ec;color:#137a3a;}
.badge.status-reiterated{background:#fdf1dc;color:#b4690e;}
.badge.status-escalated{background:#f3e8ff;color:#7c3aed;}
.badge.status-blocked{background:#fde8e8;color:#c0341d;}
.chip{display:inline-block;font-size:12px;font-weight:600;padding:2px 9px;
  border-radius:6px;background:#eef2f7;color:#374151;white-space:nowrap;}
.model-haiku{background:#e7f6ec;color:#137a3a;}
.model-sonnet{background:#e0edff;color:#1d4ed8;}
.model-opus{background:#f3e8ff;color:#7c3aed;}
.model-fable{background:#fdf1dc;color:#b4690e;}
.complexity-row{display:flex;align-items:center;gap:18px;flex-wrap:wrap;}
.score-badge{display:flex;align-items:baseline;gap:2px;border-radius:12px;
  padding:10px 16px;color:#fff;font-weight:700;}
.score-num{font-size:30px;line-height:1;}
.score-max{font-size:14px;opacity:0.85;}
.score-low{background:#16a34a;} .score-medium{background:#d97706;}
.score-high{background:#ea580c;} .score-critical{background:#dc2626;}
.score-unknown{background:#9ca3af;}
.score-note{flex:1;min-width:220px;color:var(--muted);}
.callout.danger{background:#fde8e8;border:1px solid #f4c2c2;color:#9b1c1c;font-weight:600;}
.subagent-head{display:flex;justify-content:space-between;align-items:flex-start;
  gap:12px;flex-wrap:wrap;}
.subagent-head h2{margin:0;}
ol.iterations li{margin:5px 0;}
.card details{margin:8px 0;}
.card summary{cursor:pointer;color:var(--accent);font-size:14px;}
.callout{border-radius:10px;padding:12px 14px;margin-top:12px;font-size:14px;}
.callout.warn{background:#fdf1dc;border:1px solid #f3d9a4;color:#8a5a00;}
.callout.warn h3{margin-top:0;color:#8a5a00;}
table.plan{width:100%;border-collapse:collapse;font-size:14px;}
table.plan th{text-align:left;color:var(--muted);font-weight:600;font-size:12px;
  text-transform:uppercase;letter-spacing:0.04em;border-bottom:1px solid var(--line);padding:8px;}
table.plan td{padding:10px 8px;border-bottom:1px solid var(--line);vertical-align:top;}
table.plan tr:last-child td{border-bottom:none;}
.task-id{font-weight:700;color:var(--accent);}
.deps{color:var(--muted);}
h3.after-graph{margin-top:22px;}
.legend{display:flex;gap:16px;align-items:center;flex-wrap:wrap;font-size:12px;margin:2px 0 10px;}
.legend .lg{display:inline-flex;align-items:center;gap:6px;}
.dot{display:inline-block;width:11px;height:11px;border-radius:50%;}
.st-unchanged{background:#94a3b8;} .st-new{background:#16a34a;}
.st-changed{background:#d97706;} .st-removed{background:#dc2626;}
.ba-group{border:1px solid var(--line);border-radius:12px;padding:8px 18px 16px;margin:16px 0;
  background:#fbfcfd;}
.ba-group.before{border-left:4px solid #dc2626;}
.ba-group.after{border-left:4px solid #16a34a;}
.ba-head{display:flex;align-items:center;gap:12px;margin:8px 0 4px;}
.ba-head h3{margin:0;}
.ba-tag{display:inline-block;font-size:12px;font-weight:800;letter-spacing:0.06em;
  text-transform:uppercase;padding:3px 12px;border-radius:999px;color:#fff;}
.ba-tag.before{background:#dc2626;} .ba-tag.after{background:#16a34a;}
.ba-group.seq{border-left:4px solid var(--accent);}
.ba-tag.seq{background:var(--accent);}
.seq-sub{margin:2px 0 6px;font-size:13px;}
.depgraph .seq-life{stroke:var(--line);stroke-width:1.5;stroke-dasharray:4 5;}
.depgraph .seq-note{fill:var(--hover);stroke:var(--line);stroke-width:1.5;}
.depgraph .seq-note-tx{font:13px/1.3 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;fill:var(--ink);}
.depgraph .seq-msg{font:13px -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;fill:var(--ink);}
.depgraph .seq-msg tspan{text-anchor:middle;}
.depgraph .seq-msg-left tspan{text-anchor:start;}
.depgraph .seq-note-tx tspan{text-anchor:middle;}
.depgraph .seq-part-tx tspan{text-anchor:middle;}
.depgraph .seqpart .nodebox{fill:var(--node);}
.depgraph.flow .nodebox{fill:var(--node);}
.graph-wrap{overflow-x:auto;padding:6px 0 10px;text-align:center;}
.depgraph{height:auto;display:inline-block;margin:0 auto;}
.depgraph .edge{fill:none;stroke-width:2.5;opacity:0.55;}
.depgraph .nodebox{fill:var(--node);stroke:var(--line);stroke-width:1.5;transition:stroke .12s;}
.depgraph .gnode{cursor:pointer;}
.depgraph .gnode:hover .nodebox,.depgraph .gnode:focus .nodebox{stroke:var(--accent);stroke-width:3;}
.depgraph .gnode:focus{outline:none;}
.depgraph .nid{font:800 15px -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;fill:var(--accent);}
.depgraph .ntitle{font:15px/1.25 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;fill:var(--ink);}
.modal{position:fixed;inset:0;background:rgba(17,24,39,0.45);display:none;
  align-items:center;justify-content:center;padding:20px;z-index:50;}
.modal.open{display:flex;}
.modal-card{background:var(--panel);border-radius:14px;max-width:520px;width:100%;
  padding:22px 24px;position:relative;box-shadow:0 20px 50px rgba(0,0,0,0.25);
  border:1px solid var(--line);}
.modal-card h3{margin:0 0 10px;font-size:18px;text-transform:none;letter-spacing:0;color:var(--ink);}
.modal-card p{margin:6px 0;font-size:14px;}
.modal-close{position:absolute;top:8px;right:12px;border:none;background:none;
  font-size:24px;line-height:1;cursor:pointer;color:var(--muted);}
.tabs{display:flex;gap:4px;flex-wrap:wrap;margin:8px 0 4px;border-bottom:1px solid var(--line);}
.tab-btn{background:none;border:none;padding:10px 16px;font-size:14px;font-weight:600;
  color:var(--muted);cursor:pointer;border-bottom:2px solid transparent;margin-bottom:-1px;}
.tab-btn:hover{color:var(--ink);}
.tab-btn.active{color:var(--accent);border-bottom-color:var(--accent);}
.tab-panel{display:none;}
.tab-panel.active{display:block;}

/* ---- Dark theme overrides ---- */
html[data-theme="dark"] .report-banner{background:#2c1618;border-color:#5c2a2e;color:#f7a7a7;}
html[data-theme="dark"] .report-banner.ready{background:#12241a;border-color:#245a3c;color:#7ee2a8;}
html[data-theme="dark"] .report-banner.ready h3{color:#5bd08a;}
html[data-theme="dark"] .report-banner.ready .exec-summary p{color:#c8f0d8;}
html[data-theme="dark"] .sys-chip{background:#0f1f17;border-color:#245a3c;color:#c8f0d8;}
html[data-theme="dark"] .sys-detail{color:#8fd0a5;}
html[data-theme="dark"] .callout.warn{background:#2a2109;border-color:#5a4712;color:#f0c674;}
html[data-theme="dark"] .callout.warn h3{color:#f0c674;}
html[data-theme="dark"] .callout.danger{background:#2c1618;border-color:#5c2a2e;color:#f7a7a7;}
html[data-theme="dark"] .badge.status-planned{background:#20262e;color:#aeb6c2;}
html[data-theme="dark"] .badge.status-running{background:#12233f;color:#8fbaff;}
html[data-theme="dark"] .badge.status-accepted,
html[data-theme="dark"] .badge.status-done{background:#12241a;color:#7ee2a8;}
html[data-theme="dark"] .badge.status-reiterated{background:#2a2109;color:#f0c674;}
html[data-theme="dark"] .badge.status-escalated{background:#241a33;color:#c9a4f5;}
html[data-theme="dark"] .badge.status-blocked{background:#2c1618;color:#f7a7a7;}
html[data-theme="dark"] .chip{background:#20262e;color:#c2c9d4;}
html[data-theme="dark"] .model-haiku{background:#12241a;color:#7ee2a8;}
html[data-theme="dark"] .model-sonnet{background:#12233f;color:#8fbaff;}
html[data-theme="dark"] .model-opus{background:#241a33;color:#c9a4f5;}
html[data-theme="dark"] .model-fable{background:#2a2109;color:#f0c674;}
html[data-theme="dark"] .ba-group{background:#12161c;}
html[data-theme="dark"] tr.is-done .task-id{color:#4ade80;}
html[data-theme="dark"] td.chk input{accent-color:#22c55e;}
html[data-theme="dark"] .callout.warn.banner-warn{color:#f0c674;}
"""


MODAL_HTML = (
    '<div id="fp-modal" class="modal" aria-hidden="true">'
    '<div class="modal-card" role="dialog" aria-modal="true">'
    '<button class="modal-close" aria-label="Close">&times;</button>'
    '<div id="fp-modal-body"></div></div></div>'
)


SWITCH_JS_TEMPLATE = """<script>(function(){
var TRANS=__TRANS__;var LANGS=__LANGS__;var SVGNS='http://www.w3.org/2000/svg';
function escH(s){return (s==null?'':String(s)).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');}
window.__lang=LANGS[0];
function wrapText(s,n){var words=String(s==null?'':s).split(/\\s+/).filter(Boolean);
 if(!words.length)return[''];var lines=[],cur='';
 words.forEach(function(w){
  while(w.length>n){if(cur){lines.push(cur);cur='';}lines.push(w.slice(0,n));w=w.slice(n);}
  if(!cur){cur=w;}else if(cur.length+1+w.length<=n){cur+=' '+w;}else{lines.push(cur);cur=w;}
 });if(cur)lines.push(cur);return lines;}
function applyWrap(l){
 document.querySelectorAll('[data-wrap]').forEach(function(t){
  var m=TRANS[t.getAttribute('data-wrap')];if(!m)return;
  var s=(m[l]!=null?m[l]:m['en'])||'';
  var cx=parseFloat(t.getAttribute('data-cx')),cy=parseFloat(t.getAttribute('data-cy'));
  var lh=parseFloat(t.getAttribute('data-lh')),ch=parseInt(t.getAttribute('data-chars'),10);
  var lines=wrapText(s,ch);var start=cy-(lines.length-1)*lh/2;
  while(t.firstChild)t.removeChild(t.firstChild);
  lines.forEach(function(ln,i){var ts=document.createElementNS(SVGNS,'tspan');
   ts.setAttribute('x',cx);ts.setAttribute('y',start+i*lh);ts.textContent=ln;t.appendChild(ts);});
 });}
window.__applyWrap=applyWrap;
function apply(l){
 if(LANGS.indexOf(l)<0)return;window.__lang=l;document.documentElement.lang=l;
 document.querySelectorAll('[data-i18n]').forEach(function(el){var m=TRANS[el.getAttribute('data-i18n')];if(m&&m[l]!=null)el.innerHTML=escH(m[l]).replace(/\\n/g,'<br>');});
 document.querySelectorAll('[data-i18n-text]').forEach(function(el){var m=TRANS[el.getAttribute('data-i18n-text')];if(m&&m[l]!=null)el.textContent=m[l];});
 applyWrap(l);
 document.querySelectorAll('.lang-btn').forEach(function(b){b.classList.toggle('active',b.getAttribute('data-lang')===l);});
 if(window.__reopenNode)window.__reopenNode();
}
document.querySelectorAll('.lang-btn').forEach(function(b){b.addEventListener('click',function(){apply(b.getAttribute('data-lang'));});});
window.__setLang=apply;
applyWrap(window.__lang);
})();</script>"""


GRAPH_JS_TEMPLATE = """<script>(function(){
var ND=__NODES__;var LB=__POPUP_LABELS__;
var modal=document.getElementById('fp-modal'),body=document.getElementById('fp-modal-body');
if(!modal||!body)return;
function escH(s){return (s==null?'':String(s)).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');}
function L(m){var l=window.__lang||'en';return (m&&(m[l]!=null?m[l]:m['en']))||'';}
var last=null;
function openNode(id){var n=ND[id];if(!n)return;last=id;
 var l=window.__lang||'en';var lb=LB[l]||LB['en'];
 var det=L(n.detail);det=det?escH(det).replace(/\\n/g,'<br>'):'<span class="muted">'+escH(lb.nodetail)+'</span>';
 var head=escH(L(n.title));if(n.id)head=escH(n.id)+' \\u00b7 '+head;
 var html='<h3>'+head+'</h3>';
 if(n.kind==='participant'){
  html+='<p><strong>'+escH(lb.scope)+':</strong> '+det+'</p>';
 }else if(n.kind==='flow'){
  html+='<p><strong>'+escH(lb.state)+':</strong> '+escH(L(n.state))+'</p>'
   +'<p><strong>'+escH(lb.scope)+':</strong> '+det+'</p>';
 }else{
  var deps=(n.depends_on&&n.depends_on.length)?n.depends_on.map(escH).join(', '):lb.none;
  html+='<p><strong>'+escH(lb.complexity)+':</strong> '+escH(L(n.size))+'</p>'
   +'<p><strong>'+escH(lb.depends)+':</strong> '+deps+'</p>'
   +'<p><strong>'+escH(lb.scope)+':</strong> '+det+'</p>';
 }
 body.innerHTML=html;
 modal.classList.add('open');modal.setAttribute('aria-hidden','false');}
function closeNode(){modal.classList.remove('open');modal.setAttribute('aria-hidden','true');last=null;}
window.__reopenNode=function(){if(last&&modal.classList.contains('open'))openNode(last);};
document.querySelectorAll('.gnode').forEach(function(g){
 g.addEventListener('click',function(){openNode(g.getAttribute('data-id'));});
 g.addEventListener('keydown',function(e){if(e.key==='Enter'||e.key===' '){e.preventDefault();openNode(g.getAttribute('data-id'));}});
});
modal.addEventListener('click',function(e){if(e.target===modal)closeNode();});
var cb=document.querySelector('#fp-modal .modal-close');if(cb)cb.addEventListener('click',closeNode);
document.addEventListener('keydown',function(e){if(e.key==='Escape')closeNode();});
})();</script>"""


THEME_JS = """<script>(function(){
var root=document.documentElement;
function setTheme(t){root.setAttribute('data-theme',t);
 var ico=document.querySelector('#theme-toggle .theme-ico');
 if(ico)ico.textContent=(t==='dark'?'\\u2600':'\\u263e');}
var mq=window.matchMedia&&window.matchMedia('(prefers-color-scheme: dark)');
setTheme(mq&&mq.matches?'dark':'light');
var btn=document.getElementById('theme-toggle');
if(btn)btn.addEventListener('click',function(){
 setTheme(root.getAttribute('data-theme')==='dark'?'light':'dark');});
if(mq&&mq.addEventListener)mq.addEventListener('change',function(e){setTheme(e.matches?'dark':'light');});
})();</script>"""


PAGE_TEMPLATE = """<!DOCTYPE html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>{css}</style>
</head>
<body>
<div class="wrap">
{controls}
<header class="report">
<h1 data-i18n="{title_key}">{title}</h1>
<div class="gen">{generated}</div>
{header_extra}
</header>
{body}
</div>
{script}
</body>
</html>
"""


def main():
    ap = argparse.ArgumentParser(description="Build a flight-plan report HTML.")
    ap.add_argument("plan_json", help="Path to the plan JSON file.")
    ap.add_argument("output_html", nargs="?", help="Output HTML path (optional).")
    args = ap.parse_args()

    src = Path(args.plan_json)
    if not src.exists():
        print(f"Error: plan JSON not found: {src}", file=sys.stderr)
        return 1
    try:
        plan = json.loads(src.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        print(f"Error: invalid JSON: {e}", file=sys.stderr)
        return 1
    if not plan.get("title"):
        print("Error: plan JSON must include a non-empty 'title'.", file=sys.stderr)
        return 1

    out = Path(args.output_html) if args.output_html else src.with_suffix(".plan.html")
    out.write_text(build_html(plan), encoding="utf-8")
    print(f"Wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
