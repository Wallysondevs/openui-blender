"""Example: Define your own custom OpenUI Lang 1.0 library & render it in any Blender Panel.

Run standalone with `python3 examples/custom_addon_sdk_example.py` to inspect
streaming parser states, reactive $state bindings, and system prompt generation!
"""

from openui_blender import (
    PropDef,
    RendererSession,
    create_library,
    define_action,
    define_component,
    define_function,
)

# 1. Define a custom domain-specific component library for your Blender tool
rigging_library = create_library(
    root="RigPanel",
    components=[
        define_component(
            "RigPanel",
            [
                PropDef("title", type="string", required=True),
                PropDef("controls", type="array", required=True),
            ],
            description="Root rigging control panel",
        ),
        define_component(
            "BoneSlider",
            [
                PropDef("bone_name", type="string", required=True),
                PropDef("weight", type="number", bindable=True),
            ],
            description="IK/FK blend slider for a bone chain",
        ),
        define_component(
            "PoseButton",
            [
                PropDef("label", type="string", required=True),
                PropDef("action", type="action"),
            ],
            description="Applies a pose action",
        ),
    ],
    functions=[
        define_function(
            "MirrorName",
            [PropDef("bone", type="string", required=True)],
            fn=lambda bone="": bone.replace(".L", ".R") if ".L" in bone else f"{bone}.R",
            returns="string",
            description="Returns mirrored bone name",
        )
    ],
    actions=[
        define_action(
            "SnapIKFK",
            [PropDef("chain", type="string", required=True)],
            description="Snaps IK target to FK chain",
        )
    ],
)


def main() -> None:
    print("=== Generated System Prompt Snippet ===")
    prompt = rigging_library.prompt(preamble="You build character rigging panels in Blender.")
    print("\n".join(prompt.splitlines()[:18]))
    print("...\n")

    # 2. Simulate live LLM token streaming chunk-by-chunk
    session = RendererSession(
        library=rigging_library,
        custom_actions={"SnapIKFK": lambda chain="": print(f"[Blender Action] Snapped IK/FK for {chain}!")},
    )

    program = """$arm_ik = 0.85
root = RigPanel("Biped Arm Rig", [leftSlider, rightSlider, snapBtn])
leftSlider = BoneSlider("Arm.L", $arm_ik)
rightSlider = BoneSlider(@MirrorName("Arm.L"), 1.0 - $arm_ik)
snapBtn = PoseButton("Snap IK -> FK", Action([@SnapIKFK("Arm.L"), @Set($arm_ik, 1.0)]))
"""

    print("=== Live Streaming Progress ===")
    buf = ""
    step = 36
    for idx in range(0, len(program), step):
        buf += program[idx : idx + step]
        is_done = idx + step >= len(program)
        snap = session.update(buf, is_streaming=not is_done)
        root = snap["root"]
        children_cnt = len((root or {}).get("props", {}).get("controls") or [])
        print(
            f"Chunk {idx // step + 1}: streaming={snap['is_streaming']} | "
            f"root={root['typeName'] if root else None} | rendered_controls={children_cnt}"
        )

    print("\n=== Triggering PoseButton Action ===")
    btn = snap["root"]["props"]["controls"][2]
    session.trigger_action(btn["props"]["action"], label=btn["props"]["label"])
    print("Updated $arm_ik in store:", session.store.get("$arm_ik"))


if __name__ == "__main__":
    main()
