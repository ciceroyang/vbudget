"""vbudget —— 查询相关的视觉 token 预算。

对外只暴露「发什么图」的决策，不触碰推理引擎内部。

    from vbudget import VBudget, image_tokens
"""
from .tokens import VisionSpec, image_tokens, smart_resize  # noqa: F401

__version__ = "0.1.0"

__all__ = ["VisionSpec", "image_tokens", "smart_resize", "VBudget", "PolicyParams"]


def __getattr__(name: str):
    """惰性导出重依赖模块，保证 `import vbudget.tokens` 不拖进 PIL/numpy。"""
    if name == "VBudget":
        from .pipeline import VBudget
        return VBudget
    if name == "PolicyParams":
        from .policy import PolicyParams
        return PolicyParams
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
