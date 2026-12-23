from __future__ import annotations


SCOPE_LABELS = {
    "combined": "视弹融合深度总结（视频内容 + 观众弹幕双视角）",
    "video": "仅视频内容总结",
    "danmaku": "仅弹幕舆情与高能总结",
}


def render_prompt_template(template: str, variables: dict[str, str]) -> str:
    """Render {{variable}} placeholders safely without invoking str.format on user brackets."""
    output = template
    for key, val in variables.items():
        output = output.replace(f"{{{{{key}}}}}", val)
    return output
