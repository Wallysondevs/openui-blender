"""Generic Native Blender UILayout Renderer for OpenUI Lang 1.0 trees."""

from __future__ import annotations

import textwrap
from typing import Any, Callable, Dict, List, Optional

from .icons import resolve_icon
from .lang import Library, RendererSession, is_binding, is_element_node
from .state_bridge import encode_action_payload, find_slot, select_slider_prop_name

ComponentDrawFn = Callable[["BlenderOpenUIRenderer", Any, Any, Dict[str, Any], "DrawContext"], None]


class DrawContext:
    """Scoped context carried down the component tree during Blender UILayout.draw()."""

    def __init__(
        self,
        blender_context: Any,
        session: RendererSession,
        is_streaming: bool = False,
        form_name: Optional[str] = None,
        depth: int = 0,
    ):
        self.bctx = blender_context
        self.scene = getattr(blender_context, "scene", None)
        self.session = session
        self.is_streaming = is_streaming
        self.form_name = form_name
        self.depth = depth

    def child_scope(self, form_name: Optional[str] = None) -> "DrawContext":
        return DrawContext(
            blender_context=self.bctx,
            session=self.session,
            is_streaming=self.is_streaming,
            form_name=form_name if form_name is not None else self.form_name,
            depth=self.depth + 1,
        )


class BlenderOpenUIRenderer:
    """Renders an evaluated OpenUI Lang ElementNode tree into native Blender `bpy.types.UILayout`."""

    def __init__(
        self,
        library: Optional[Library] = None,
        custom_renderers: Optional[Dict[str, ComponentDrawFn]] = None,
    ):
        self.library = library
        self._renderers: Dict[str, ComponentDrawFn] = {
            "Stack": _draw_stack,
            "Card": _draw_card,
            "Header": _draw_header,
            "Text": _draw_text,
            "Badge": _draw_badge,
            "Tag": _draw_badge,
            "Metric": _draw_metric,
            "Progress": _draw_progress,
            "Separator": _draw_separator,
            "Slider": _draw_slider,
            "Toggle": _draw_toggle,
            "ColorPicker": _draw_color_picker,
            "Vector3": _draw_vector3,
            "Input": _draw_input,
            "Select": _draw_select,
            "Tabs": _draw_tabs,
            "Button": _draw_button,
            "Form": _draw_form,
            "Table": _draw_table,
        }
        if custom_renderers:
            self._renderers.update(custom_renderers)

    def register_component(self, type_name: str, draw_fn: ComponentDrawFn) -> None:
        """Register or override a custom native Blender component renderer."""
        self._renderers[type_name] = draw_fn

    def draw(
        self,
        layout: Any,
        blender_context: Any,
        session: RendererSession,
        snapshot: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Entry point called from a Blender Panel's `draw(self, context)` method."""
        if snapshot is None:
            if not session.source_text:
                return
            snapshot = session.update(session.source_text, is_streaming=False)

        root = snapshot.get("root")
        is_streaming = bool(snapshot.get("is_streaming", False))

        if root is None:
            if is_streaming:
                box = layout.box()
                box.label(text="Streaming OpenUI tree...", icon=resolve_icon("refresh", "FILE_REFRESH"))
            return

        dctx = DrawContext(
            blender_context=blender_context,
            session=session,
            is_streaming=is_streaming,
        )
        self.draw_node(layout, root, dctx)

    def draw_node(self, layout: Any, node: Any, dctx: DrawContext) -> None:
        if node is None or dctx.depth > 24:
            return
        if isinstance(node, list):
            for item in node:
                self.draw_node(layout, item, dctx.child_scope())
            return
        if not is_element_node(node):
            if isinstance(node, (str, int, float)):
                layout.label(text=str(node))
            return

        type_name = node.get("typeName", "")
        props = node.get("props") or {}
        draw_fn = self._renderers.get(type_name)
        if draw_fn is None:
            box = layout.box()
            box.label(text=f"[{type_name}]", icon=resolve_icon("info", "INFO"))
            return

        try:
            draw_fn(self, layout, node, props, dctx)
        except Exception as exc:
            err_box = layout.box()
            err_box.alert = True
            err_box.label(text=f"{type_name}: {str(exc)[:48]}", icon=resolve_icon("error", "ERROR"))

    def draw_children(self, layout: Any, children: Any, dctx: DrawContext) -> None:
        if not children:
            return
        if isinstance(children, list):
            for child in children:
                if child is not None:
                    self.draw_node(layout, child, dctx)
        elif is_element_node(children):
            self.draw_node(layout, children, dctx)


# ─────────────────────────────────────────────────────────────────────────────
# Native Blender Component Implementations
# ─────────────────────────────────────────────────────────────────────────────


def _extract_binding_or_val(raw_prop: Any, session: RendererSession, default: Any = None):
    """Return (binding_key_or_None, resolved_value)."""
    if is_binding(raw_prop):
        bkey = raw_prop["$binding"]
        val = session.store.get(bkey)
        return bkey, (default if val is None else val)
    return None, (default if raw_prop is None else raw_prop)


def _draw_stack(renderer: BlenderOpenUIRenderer, layout: Any, _node: Any, props: Dict[str, Any], dctx: DrawContext) -> None:
    direction = str(props.get("direction") or "column").lower()
    children = props.get("children") or []
    if direction == "row":
        container = layout.row(align=False)
    else:
        container = layout.column(align=False)
    renderer.draw_children(container, children, dctx.child_scope())


def _draw_card(renderer: BlenderOpenUIRenderer, layout: Any, node: Any, props: Dict[str, Any], dctx: DrawContext) -> None:
    box = layout.box()
    title = str(props.get("title") or "")
    subtitle = props.get("subtitle")
    icon_id = resolve_icon(props.get("icon"), "NONE")
    collapsible = bool(props.get("collapsible", False))
    comp_id = str(node.get("componentId") or node.get("statementId") or title)

    is_collapsed = False
    if collapsible and dctx.scene is not None and hasattr(dctx.scene, "openui_ui_items"):
        for item in dctx.scene.openui_ui_items:
            if item.item_id == comp_id:
                is_collapsed = bool(item.collapsed)
                break

    header_row = box.row(align=True)
    if collapsible:
        tri = "TRIA_RIGHT" if is_collapsed else "TRIA_DOWN"
        op = header_row.operator("openui.toggle_card", text=title, icon=tri, emboss=False)
        op.card_id = comp_id
    else:
        if icon_id != "NONE":
            header_row.label(text=title, icon=icon_id)
        else:
            header_row.label(text=title)

    if subtitle and not is_collapsed:
        sub_row = box.row(align=True)
        sub_row.enabled = False
        sub_row.label(text=str(subtitle))

    if not is_collapsed:
        body = box.column(align=False)
        renderer.draw_children(body, props.get("children") or [], dctx.child_scope())


def _draw_header(_renderer: BlenderOpenUIRenderer, layout: Any, _node: Any, props: Dict[str, Any], _dctx: DrawContext) -> None:
    col = layout.column(align=True)
    row = col.row(align=True)
    row.scale_y = 1.15
    icon_id = resolve_icon(props.get("icon"), "SHADERFX")
    row.label(text=str(props.get("title") or ""), icon=icon_id)
    subtitle = props.get("subtitle")
    if subtitle:
        sub = col.row(align=True)
        sub.enabled = False
        sub.label(text=str(subtitle))


def _draw_text(_renderer: BlenderOpenUIRenderer, layout: Any, _node: Any, props: Dict[str, Any], _dctx: DrawContext) -> None:
    raw = str(props.get("text") or "")
    variant = str(props.get("variant") or "body").lower()
    icon_id = resolve_icon(props.get("icon"), "NONE")

    if variant == "code":
        box = layout.box()
        col = box.column(align=True)
    else:
        col = layout.column(align=True)
        if variant == "muted":
            col.enabled = False

    lines: List[str] = []
    for paragraph in raw.splitlines() or [""]:
        wrapped = textwrap.wrap(paragraph, width=42) or [""]
        lines.extend(wrapped)

    for idx, line in enumerate(lines):
        use_icon = icon_id if (idx == 0 and icon_id != "NONE") else "NONE"
        row = col.row(align=True)
        if variant == "heading":
            row.scale_y = 1.15
        row.label(text=line, icon=use_icon)


def _draw_badge(_renderer: BlenderOpenUIRenderer, layout: Any, _node: Any, props: Dict[str, Any], _dctx: DrawContext) -> None:
    text = str(props.get("text") or "")
    tone = str(props.get("tone") or props.get("color") or "info").lower()
    tone_icon_map = {
        "success": "check",
        "green": "check",
        "warning": "warning",
        "error": "error",
        "red": "error",
        "info": "info",
        "gray": "info",
    }
    icon_id = resolve_icon(tone_icon_map.get(tone, "info"), "INFO")
    row = layout.row(align=True)
    if tone in ("error", "red"):
        row.alert = True
    row.label(text=text, icon=icon_id)


def _draw_metric(_renderer: BlenderOpenUIRenderer, layout: Any, _node: Any, props: Dict[str, Any], _dctx: DrawContext) -> None:
    box = layout.box()
    col = box.column(align=True)
    top = col.row(align=True)
    top.enabled = False
    top.label(text=str(props.get("label") or ""))
    val = props.get("value")
    unit = str(props.get("unit") or "").strip()
    if isinstance(val, float):
        val_str = f"{val:.2f}".rstrip("0").rstrip(".")
    else:
        val_str = str(val if val is not None else "—")
    if unit:
        val_str = f"{val_str} {unit}"
    bot = col.row(align=True)
    bot.scale_y = 1.15
    bot.label(text=val_str)


def _draw_progress(_renderer: BlenderOpenUIRenderer, layout: Any, _node: Any, props: Dict[str, Any], _dctx: DrawContext) -> None:
    label = str(props.get("label") or "")
    try:
        val = float(props.get("value") or 0.0)
        max_v = max(1e-6, float(props.get("max") if props.get("max") is not None else 100.0))
    except (TypeError, ValueError):
        val, max_v = 0.0, 100.0
    factor = max(0.0, min(1.0, val / max_v))
    pct = int(round(factor * 100))

    if hasattr(layout, "progress"):
        layout.progress(text=f"{label} ({pct}%)", factor=factor)
    else:
        # Clean Blender 4.0 fallback bar
        bars = int(round(factor * 12))
        visual = "█" * bars + "░" * (12 - bars)
        row = layout.split(factor=0.52, align=True)
        row.label(text=label)
        row.label(text=f"{visual} {pct}%")


def _draw_separator(_renderer: BlenderOpenUIRenderer, layout: Any, _node: Any, _props: Dict[str, Any], _dctx: DrawContext) -> None:
    layout.separator()


def _draw_slider(_renderer: BlenderOpenUIRenderer, layout: Any, _node: Any, props: Dict[str, Any], dctx: DrawContext) -> None:
    label = str(props.get("label") or "")
    min_v = float(props.get("min") if props.get("min") is not None else 0.0)
    max_v = float(props.get("max") if props.get("max") is not None else 1.0)
    step_v = float(props.get("step") if props.get("step") is not None else 0.01)

    bkey, val = _extract_binding_or_val(props.get("value"), dctx.session, min_v)
    slot = find_slot(dctx.scene, bkey) if bkey else None

    row = layout.row(align=True)
    if slot is not None:
        prop_attr = select_slider_prop_name(min_v, max_v, step_v)
        row.prop(slot, prop_attr, text=label, slider=True)
    else:
        row.label(text=f"{label}: {val}")


def _draw_toggle(_renderer: BlenderOpenUIRenderer, layout: Any, _node: Any, props: Dict[str, Any], dctx: DrawContext) -> None:
    label = str(props.get("label") or "")
    bkey, val = _extract_binding_or_val(props.get("value"), dctx.session, False)
    slot = find_slot(dctx.scene, bkey) if bkey else None

    row = layout.row(align=True)
    if slot is not None:
        row.prop(slot, "bool_val", text=label, toggle=True)
    else:
        icon_id = "CHECKBOX_HLT" if val else "CHECKBOX_DEHLT"
        row.label(text=label, icon=resolve_icon(icon_id, "INFO"))


def _draw_color_picker(_renderer: BlenderOpenUIRenderer, layout: Any, _node: Any, props: Dict[str, Any], dctx: DrawContext) -> None:
    label = str(props.get("label") or "Color")
    bkey, val = _extract_binding_or_val(props.get("value"), dctx.session, "#00e5ff")
    slot = find_slot(dctx.scene, bkey) if bkey else None

    row = layout.split(factor=0.58, align=True)
    row.label(text=label)
    if slot is not None:
        row.prop(slot, "color_val", text="")
    else:
        row.label(text=str(val))


def _draw_vector3(_renderer: BlenderOpenUIRenderer, layout: Any, _node: Any, props: Dict[str, Any], dctx: DrawContext) -> None:
    label = str(props.get("label") or "Vector")
    bkey, val = _extract_binding_or_val(props.get("value"), dctx.session, [0.0, 0.0, 0.0])
    slot = find_slot(dctx.scene, bkey) if bkey else None

    col = layout.column(align=True)
    if slot is not None:
        col.prop(slot, "vec3_val", text=label)
    else:
        col.label(text=f"{label}: {val}")


def _draw_input(_renderer: BlenderOpenUIRenderer, layout: Any, _node: Any, props: Dict[str, Any], dctx: DrawContext) -> None:
    name = str(props.get("name") or "Input")
    placeholder = str(props.get("placeholder") or "")
    bkey, val = _extract_binding_or_val(props.get("value"), dctx.session, "")
    slot = find_slot(dctx.scene, bkey) if bkey else None

    col = layout.column(align=True)
    if slot is not None:
        import bpy  # type: ignore

        if bpy.app.version >= (4, 1, 0) and placeholder:
            col.prop(slot, "str_val", text=name, placeholder=placeholder)
        else:
            col.prop(slot, "str_val", text=name)
    else:
        col.label(text=f"{name}: {val or placeholder}")


def _draw_select(_renderer: BlenderOpenUIRenderer, layout: Any, _node: Any, props: Dict[str, Any], dctx: DrawContext) -> None:
    name = str(props.get("name") or "")
    items = props.get("items") or []
    bkey, cur_val = _extract_binding_or_val(props.get("value"), dctx.session, "")

    parsed_options: List[tuple[str, str]] = []
    for item in items:
        if is_element_node(item) and item.get("typeName") == "SelectItem":
            ip = item.get("props") or {}
            parsed_options.append((str(ip.get("value", "")), str(ip.get("label", ip.get("value", "")))))
        elif isinstance(item, dict):
            parsed_options.append((str(item.get("value", "")), str(item.get("label", item.get("value", "")))))

    if not parsed_options:
        return

    col = layout.column(align=True)
    if name:
        lbl = col.row(align=True)
        lbl.enabled = False
        lbl.label(text=name)

    btn_row = col.row(align=True)
    for opt_val, opt_label in parsed_options:
        is_selected = str(cur_val) == opt_val
        op = btn_row.operator("openui.set_state_value", text=opt_label, depress=is_selected)
        op.state_key = bkey or f"${name}"
        op.value_json = f'"{opt_val}"'


def _draw_tabs(renderer: BlenderOpenUIRenderer, layout: Any, node: Any, props: Dict[str, Any], dctx: DrawContext) -> None:
    tabs = [t for t in (props.get("tabs") or []) if is_element_node(t) and t.get("typeName") == "TabItem"]
    if not tabs:
        return

    comp_id = str(node.get("componentId") or props.get("name") or "tabs")
    bkey, bound_active = _extract_binding_or_val(props.get("active"), dctx.session, "")

    first_id = str((tabs[0].get("props") or {}).get("id") or "0")
    active_id = str(bound_active) if bound_active else ""

    if not active_id and dctx.scene is not None and hasattr(dctx.scene, "openui_ui_items"):
        for item in dctx.scene.openui_ui_items:
            if item.item_id == comp_id and item.active_tab:
                active_id = item.active_tab
                break
    if not active_id:
        active_id = first_id

    tab_bar = layout.row(align=True)
    selected_tab_node = tabs[0]
    for tab in tabs:
        tp = tab.get("props") or {}
        tid = str(tp.get("id") or "")
        tlabel = str(tp.get("label") or tid)
        ticon = resolve_icon(tp.get("icon"), "NONE")
        is_sel = tid == active_id
        if is_sel:
            selected_tab_node = tab
        if bkey:
            op = tab_bar.operator("openui.set_state_value", text=tlabel, icon=ticon, depress=is_sel)
            op.state_key = bkey
            op.value_json = f'"{tid}"'
        else:
            op = tab_bar.operator("openui.switch_tab", text=tlabel, icon=ticon, depress=is_sel)
            op.tabs_id = comp_id
            op.tab_id = tid

    pane = layout.box()
    pane_children = (selected_tab_node.get("props") or {}).get("children") or []
    renderer.draw_children(pane.column(align=False), pane_children, dctx.child_scope())


def _draw_button(_renderer: BlenderOpenUIRenderer, layout: Any, _node: Any, props: Dict[str, Any], dctx: DrawContext) -> None:
    label = str(props.get("label") or "Run")
    variant = str(props.get("variant") or "secondary").lower()
    icon_id = resolve_icon(props.get("icon"), "NONE")
    action_val = props.get("action")

    row = layout.row(align=True)
    row.scale_y = 1.2 if variant == "primary" else 1.05
    if variant == "danger":
        row.alert = True
    if dctx.is_streaming:
        row.enabled = False

    op = row.operator(
        "openui.trigger_action",
        text=label,
        icon=icon_id,
        depress=(variant == "primary"),
    )
    op.label = label
    op.form_name = dctx.form_name or ""
    op.action_json = encode_action_payload(action_val)


def _draw_form(renderer: BlenderOpenUIRenderer, layout: Any, _node: Any, props: Dict[str, Any], dctx: DrawContext) -> None:
    fname = str(props.get("name") or "form")
    col = layout.column(align=False)
    renderer.draw_children(col, props.get("children") or [], dctx.child_scope(form_name=fname))


def _draw_table(_renderer: BlenderOpenUIRenderer, layout: Any, _node: Any, props: Dict[str, Any], _dctx: DrawContext) -> None:
    cols_raw = [c for c in (props.get("columns") or []) if is_element_node(c) and c.get("typeName") == "Col"]
    if not cols_raw:
        return

    headers: List[str] = []
    col_cells: List[List[Any]] = []
    max_rows = 0
    for c in cols_raw:
        cp = c.get("props") or {}
        headers.append(str(cp.get("label") or ""))
        data = cp.get("data") if isinstance(cp.get("data"), list) else []
        col_cells.append(data)
        max_rows = max(max_rows, len(data))

    box = layout.box()
    col_layout = box.column(align=True)

    # Header row
    hrow = col_layout.row(align=True)
    for h in headers:
        hrow.label(text=h)
    col_layout.separator()

    # Data rows (cap at 25 in sidebar for responsiveness)
    for r_idx in range(min(max_rows, 25)):
        rrow = col_layout.row(align=True)
        for c_idx in range(len(headers)):
            cells = col_cells[c_idx]
            cell_val = cells[r_idx] if r_idx < len(cells) else ""
            rrow.label(text=str(cell_val if cell_val is not None else ""))
