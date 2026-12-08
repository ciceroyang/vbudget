"""vbudget —— 查询相关的视觉 token 预算。

对外只暴露「发什么图」的决策，不触碰推理引擎内部。

    from vbudget import VBudget, image_tokens
"""
from .tokens import VisionSpec, image_tokens, smart_resize

try:                                   # 与 pyproject 单一来源，避免版本号漂移
    from importlib.metadata import version as _pkg_version

    __version__ = _pkg_version("vbudget")
except Exception:                      # 未安装（直接跑源码）时的兜底
    __version__ = "0.3.0"

__all__ = ["PolicyParams", "VBudget", "VisionSpec", "image_tokens", "smart_resize"]


def __getattr__(name: str):
    """惰性导出重依赖模块，保证 `import vbudget.tokens` 不拖进 PIL/numpy。"""
    if name == "VBudget":
        from .pipeline import VBudget
        return VBudget
    if name == "PolicyParams":
        from .policy import PolicyParams
        return PolicyParams
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
