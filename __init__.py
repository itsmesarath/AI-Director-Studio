"""ComfyUI-ContinuityStudio: plan, build, check and assemble long multi-shot AI videos
with a locked cast and locked locations. Zero-cost nodes + the Continuity Studio app.
Generation runs only from the normal Queue button or the app's confirmed Queue action.

Prompt rules adapted from Serge Shima - github.com/smixs/visual-skills (CC BY 4.0).
"""
from .nodes import NODE_CLASS_MAPPINGS, NODE_DISPLAY_NAME_MAPPINGS
from .cs_nodes_v5 import NODE_CLASS_MAPPINGS as _V5N, NODE_DISPLAY_NAME_MAPPINGS as _V5D

NODE_CLASS_MAPPINGS = {**NODE_CLASS_MAPPINGS, **_V5N}
NODE_DISPLAY_NAME_MAPPINGS = {**NODE_DISPLAY_NAME_MAPPINGS, **_V5D}

WEB_DIRECTORY = "./web"

try:
    from . import cs_server  # noqa: F401  registers /cs/api/* routes
except Exception as _e:  # pragma: no cover
    import traceback
    print("[ContinuityStudio] app routes not registered:", _e)
    traceback.print_exc()

try:
    from .ads import server as _ads_server  # noqa: F401  registers /ads/api/* (AI Director Studio, the rebuild)
except Exception as _e:  # pragma: no cover
    import traceback
    print("[AI Director Studio] routes not registered:", _e)
    traceback.print_exc()

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS", "WEB_DIRECTORY"]
