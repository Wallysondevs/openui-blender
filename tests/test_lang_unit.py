"""Unit tests for the pure-Python OpenUI Lang 1.0 library, prompt, streaming, store, and session."""

from __future__ import annotations

import unittest

from openui_blender.lang import (
    Library,
    PropDef,
    RendererSession,
    auto_close,
    build_message,
    create_library,
    create_parser,
    create_store,
    create_streaming_parser,
    define_action,
    define_component,
    define_function,
    generate_system_prompt,
    is_action_plan,
    is_binding,
    is_element_node,
    json_to_openui,
    merge_statements,
    parse_message,
    validate_library,
)


def _build_blender_test_library() -> Library:
    stack = define_component(
        "Stack",
        [
            PropDef("children", type="array", items_ref="*", required=True),
            PropDef("direction", type="string", enum=["row", "column"], default="column"),
        ],
        description="Vertical or horizontal layout stack",
    )
    label = define_component(
        "Label",
        [PropDef("text", type="string", required=True)],
        description="Static or reactive text label",
    )
    slider = define_component(
        "Slider",
        [
            PropDef("name", type="string", required=True),
            PropDef("value", type="number", bindable=True),
            PropDef("min", type="number", default=0),
            PropDef("max", type="number", default=10),
        ],
        description="Numeric slider with two-way state binding",
    )
    button = define_component(
        "Button",
        [
            PropDef("label", type="string", required=True),
            PropDef("action", type="ActionExpression"),
        ],
        description="Action button",
    )
    fmt_fn = define_function(
        "FormatScale",
        [PropDef("val", type="number", required=True)],
        fn=lambda val: f"{val:.2f}x",
        returns="string",
        description="Formats scale factor with 2 decimals",
    )
    dict_fn = define_function(
        "CombineVec",
        [
            PropDef("x", type="number", required=True),
            PropDef("y", type="number", required=True),
        ],
        fn=lambda args: f"({args['x']}, {args['y']})",
        returns="string",
        description="Combines 2D coordinates",
    )
    select_act = define_action(
        "SelectObject",
        [PropDef("object_name", type="string", required=True)],
        description="Selects an object in the Blender scene",
    )
    return create_library(
        components=[stack, label, slider, button],
        root="Stack",
        functions=[fmt_fn, dict_fn],
        actions=[select_act],
        library_id="blender-ui",
        version="1.0.0",
    )


class TestLangUnit(unittest.TestCase):
    def setUp(self) -> None:
        self.lib = _build_blender_test_library()

    def test_library_spec_schema_and_validation(self) -> None:
        spec = self.lib.to_spec()
        self.assertEqual(spec["id"], "blender-ui")
        self.assertEqual(spec["version"], "1.0.0")
        self.assertEqual(spec["root"], "Stack")
        self.assertIn("ActionExpression", spec["schema"]["$defs"])
        self.assertIn("$binding<number>", spec["components"]["Slider"]["signature"])
        self.assertIn("FormatScale(val: number) → string", spec["functions"]["FormatScale"]["signature"])
        self.assertIn("SelectObject(object_name: string)", spec["actions"]["SelectObject"]["signature"])
        self.assertEqual(validate_library(spec), [])

        reloaded = Library.from_spec(
            spec,
            custom_functions={"FormatScale": lambda v: f"{v:.2f}x"},
        )
        self.assertTrue(reloaded.is_prop_bindable("Slider", "value"))
        self.assertFalse(reloaded.is_prop_bindable("Slider", "name"))

    def test_prompt_generation_deterministic(self) -> None:
        p1 = self.lib.prompt(
            preamble="Custom Blender UI assistant.",
            rules=["Keep panels compact"],
            examples=['root = Stack([Label("Ready")])'],
            edit_mode=True,
            bindings=True,
            tools=[
                {
                    "name": "list_objects",
                    "description": "Lists scene objects",
                    "inputSchema": {"type": "object", "properties": {"type": {"type": "string"}}},
                    "outputSchema": {"type": "object", "properties": {"items": {"type": "array"}}},
                }
            ],
        )
        p2 = generate_system_prompt(
            self.lib,
            preamble="Custom Blender UI assistant.",
            rules=["Keep panels compact"],
            examples=['root = Stack([Label("Ready")])'],
            edit_mode=True,
            bindings=True,
            tools=[
                {
                    "name": "list_objects",
                    "description": "Lists scene objects",
                    "inputSchema": {"type": "object", "properties": {"type": {"type": "string"}}},
                    "outputSchema": {"type": "object", "properties": {"items": {"type": "array"}}},
                }
            ],
        )
        self.assertEqual(p1, p2)
        self.assertIn("Custom Blender UI assistant.", p1)
        self.assertIn("@FormatScale(val: number) → string", p1)
        self.assertIn("@SelectObject(object_name: string)", p1)
        self.assertIn("## Edit Mode", p1)
        self.assertIn("list_objects(type?: string)", p1)
        self.assertIn("- Keep panels compact", p1)

    def test_auto_close_and_message_protocol(self) -> None:
        closed, inc = auto_close('root = Stack([Label("hel\\')
        self.assertTrue(inc)
        self.assertEqual(closed, 'root = Stack([Label("hel\\\\")])')

        msg = build_message(
            'root = Stack([Label("Hi")])',
            context={"selected": "Cube"},
            attributes={"library": "blender-ui@1.0.0"},
            end=True,
        )
        parsed = parse_message(msg)
        self.assertEqual(parsed["content"], 'root = Stack([Label("Hi")])')
        self.assertEqual(parsed["context"], {"selected": "Cube"})
        self.assertEqual(parsed["attributes"]["library"], "blender-ui@1.0.0")
        self.assertTrue(parsed["end"])

        # Streaming partial marker holdback
        partial = "root = Stack([])\n]]>openui:con"
        held = parse_message(partial, streaming=True)
        self.assertEqual(held["content"], "root = Stack([])")
        self.assertFalse(held["end"])

    def test_store_reactive_lifecycle(self) -> None:
        store = create_store({"$persisted": 42})
        changes: list[dict] = []
        unsub = store.subscribe(lambda snap: changes.append(snap))

        store.seed_defaults({"$scale": 1.0, "$persisted": 0})
        self.assertEqual(store.get("$persisted"), 42)  # persisted value preserved!
        self.assertEqual(store.get("$scale"), 1.0)

        # Updating pristine default during streaming replaces it
        store.seed_defaults({"$scale": 1.5})
        self.assertEqual(store.get("$scale"), 1.5)

        # User write marks non-pristine; subsequent seed_defaults does NOT overwrite
        store.set("$scale", 3.0)
        store.seed_defaults({"$scale": 2.0})
        self.assertEqual(store.get("$scale"), 3.0)

        # Reset restores declared default
        store.reset("$scale")
        self.assertEqual(store.get("$scale"), 2.0)
        self.assertGreaterEqual(len(changes), 3)
        unsub()

    def test_streaming_session_bindings_and_patch(self) -> None:
        session = RendererSession(self.lib)
        chunks = [
            "$scale = 1\nroot = Stack([hdr, sld])\n",
            'hdr = Label("Scale: " + @FormatScale($scale))\n',
            'sld = Slider("scale", $scale, 0, 10)\n',
        ]
        acc = ""
        for ch in chunks[:-1]:
            acc += ch
            frame = session.update(acc, is_streaming=True)
            self.assertTrue(frame["is_streaming"])
            self.assertEqual(frame["errors"], [])

        acc += chunks[-1]
        final = session.update(acc, is_streaming=False)
        self.assertFalse(final["is_streaming"])
        self.assertEqual(final["errors"], [])
        self.assertTrue(is_element_node(final["root"]))

        children = final["root"]["props"]["children"]
        self.assertEqual(children[0]["props"]["text"], "Scale: 1.00x")
        val_binding = children[1]["props"]["value"]
        self.assertTrue(is_binding(val_binding))
        self.assertEqual(val_binding["$binding"], "$scale")

        # Simulate user dragging slider via two-way binding
        session.set_binding(val_binding, 2.5)
        updated = session.evaluate()
        self.assertEqual(updated["root"]["props"]["children"][0]["props"]["text"], "Scale: 2.50x")

        # Apply incremental edit patch — user's $scale = 2.5 must survive!
        patched = session.apply_patch(
            'root = Stack([hdr, vec, sld])\nvec = Label(@CombineVec($scale, 4))',
            is_streaming=False,
        )
        self.assertEqual(patched["state"]["$scale"], 2.5)
        p_children = patched["root"]["props"]["children"]
        self.assertEqual(len(p_children), 3)
        self.assertEqual(p_children[1]["props"]["text"], "(2.5, 4)")

        # Round-trip serialization
        serialized = json_to_openui(patched["root"], self.lib, patched["state"])
        reparsed = create_parser(self.lib).parse(serialized)
        self.assertIsNotNone(reparsed["root"])

    def test_queries_mutations_each_and_custom_actions(self) -> None:
        objects_db = [{"name": "Cube"}, {"name": "Camera"}]
        selected: list[str] = []
        assistant_msgs: list[tuple[str, object]] = []

        def list_objects(args: dict) -> dict:
            prefix = args.get("prefix") or ""
            return {"rows": [o for o in objects_db if o["name"].startswith(prefix)]}

        def add_object(args: dict) -> dict:
            objects_db.append({"name": args["name"]})
            return {"ok": True}

        session = RendererSession(
            library=self.lib,
            tool_provider={"list_objects": list_objects, "add_object": add_object},
            custom_actions={"SelectObject": lambda object_name: selected.append(object_name)},
            on_to_assistant=lambda msg, ctx: assistant_msgs.append((msg, ctx)),
        )

        program = """
$prefix = ""
$newName = "Light"
objs = Query("list_objects", {prefix: $prefix}, {rows: []})
createObj = Mutation("add_object", {name: $newName})
root = Stack([countLbl, buttons, addBtn])
countLbl = Label("Count: " + @Count(objs.rows))
buttons = Stack(@Each(objs.rows, "o", Button(o.name, @SelectObject(o.name))))
addBtn = Button("Add", Action([@Run(createObj), @Run(objs), @ToAssistant("Added", {name: $newName})]))
"""
        frame = session.update(program, is_streaming=False)
        self.assertEqual(frame["errors"], [])
        root_children = frame["root"]["props"]["children"]
        self.assertEqual(root_children[0]["props"]["text"], "Count: 2")

        # Click first @Each button ("Cube") -> fires custom action SelectObject("Cube")
        each_btns = root_children[1]["props"]["children"]
        self.assertEqual(len(each_btns), 2)
        self.assertTrue(is_action_plan(each_btns[0]["props"]["action"]))
        evs = session.trigger_action(each_btns[0]["props"]["action"], label="Cube")
        self.assertEqual(selected, ["Cube"])
        self.assertEqual(evs[0]["type"], "SelectObject")
        self.assertEqual(evs[0]["params"], {"object_name": "Cube"})

        # Click Add button -> runs Mutation, re-fetches Query, notifies ToAssistant
        add_btn = root_children[2]
        evs2 = session.trigger_action(add_btn["props"]["action"], label="Add")
        self.assertEqual(len(objects_db), 3)
        self.assertEqual(assistant_msgs, [("Added", {"name": "Light"})])
        self.assertEqual(evs2[0]["type"], "continue_conversation")
        refreshed = session.evaluate()
        self.assertEqual(refreshed["root"]["props"]["children"][0]["props"]["text"], "Count: 3")

    def test_merge_statements_delete_and_gc(self) -> None:
        base = 'root = Stack([a, b])\na = Label("A")\nb = Label("B")\n$x = 1'
        patch = "root = Stack([a])\n$x = null"
        merged = merge_statements(base, patch)
        self.assertIn("root = Stack([a])", merged)
        self.assertIn('a = Label("A")', merged)
        self.assertNotIn("b =", merged)
        self.assertNotIn("$x", merged)

    def test_streaming_parser_direct(self) -> None:
        sp = create_streaming_parser(self.lib)
        r1 = sp.push('root = Stack([Label("Hel')
        self.assertTrue(r1["meta"]["incomplete"])
        self.assertEqual(r1["root"]["props"]["children"][0]["props"]["text"], "Hel")
        r2 = sp.push('lo")])\n', complete=True)
        self.assertFalse(r2["meta"]["incomplete"])
        self.assertEqual(r2["root"]["props"]["children"][0]["props"]["text"], "Hello")

    def test_custom_action_optional_defaults_and_json_roundtrip_dispatch(self) -> None:
        import json

        spawn_calls: list[tuple[str, str, str]] = []
        spawn_act = define_action(
            "SpawnPrimitive",
            [
                PropDef("kind", type="string", required=True),
                PropDef("name", type="string", default="HeroMesh"),
                PropDef("color", type="string", default="#00e5ff"),
            ],
        )
        btn = define_component(
            "Button",
            [
                PropDef("label", type="string", required=True),
                PropDef("action", type="action"),
            ],
        )
        stk = define_component("Stack", [PropDef("children", type="array", required=True)])
        lib = create_library([stk, btn], root="Stack", actions=[spawn_act])

        session = RendererSession(
            lib,
            custom_actions={
                "SpawnPrimitive": lambda kind, name, color: spawn_calls.append((kind, name, color))
            },
        )
        frame = session.update('root = Stack([Button("Spawn", @SpawnPrimitive("monkey"))])')
        self.assertEqual(frame["errors"], [])
        raw_plan = frame["root"]["props"]["children"][0]["props"]["action"]
        # Simulate Blender operator JSON serialization boundary
        decoded_plan = json.loads(json.dumps(raw_plan))
        session.trigger_action(decoded_plan, label="Spawn")
        self.assertEqual(spawn_calls, [("monkey", "HeroMesh", "#00e5ff")])

    def test_blender_studio_library_compatibility(self) -> None:
        try:
            from openui_blender.components import BLENDER_STUDIO_PREAMBLE, create_blender_library
        except ImportError:
            self.skipTest("openui_blender.components not present")

        blib = create_blender_library()
        self.assertEqual(validate_library(blib.to_spec()), [])
        prompt = blib.prompt(preamble=BLENDER_STUDIO_PREAMBLE, edit_mode=True, bindings=True)
        self.assertIn("ActionExpression", prompt)
        self.assertIn("@SpawnPrimitive", prompt)
        self.assertIn("@FormatUnit", prompt)


if __name__ == "__main__":
    unittest.main()
