"""Attach the AI Director Studio routes to ComfyUI. Imported by the pack's __init__ inside a try: if this fails,
the old app keeps working. Projects live in their own folder, beside (never inside) the old app's projects."""
import os

import folder_paths
from server import PromptServer

from . import providers as PV
from . import local_ai as LA
from . import web_routes, model_router, model_center
from . import adaptive_director as AD

USER = os.path.join(folder_paths.get_user_directory(), "default")
ROOT = os.path.join(USER, "ai_director_studio", "projects")
OLD_DIR = os.path.join(USER, "continuity_studio")


def resolve(token):
    """An old project's file token ({input}/..., {output}/..., {user}/...) -> a path on this machine."""
    if not token:
        return None
    for tok, base in (("{input}", folder_paths.get_input_directory()), ("{output}", folder_paths.get_output_directory()),
                      ("{user}", folder_paths.get_user_directory())):
        if token.startswith(tok):
            return os.path.join(base, token[len(tok):].lstrip("/\\").replace("/", os.sep))
    return token if os.path.isabs(token) else None


def _ai_status():
    """Is the local AI there for the Prompter? Asked, never started: the Studio does not start Ollama."""
    tags=model_center.installed()
    up=tags is not None
    pref = LA.preferences(_cloud)
    models=LA.models(_cloud)
    available=[m for m in models if up and m in tags and not tags[m].get("remote_host") and not tags[m].get("remote_model")]
    native=AD.installed()
    available+=native
    if native or pref["model"] in AD.PROFILES:
        models=(*models,*AD.PROFILES)
    return {**pref, "reachable": up or bool(native), "installed": pref["model"] in available,
            "models": models, "available": available,
            "why": "" if pref["model"] in available else "Check your installed models in Local intelligence."}


def _chat(system, user, schema, *, creative=False, images=None, planning=False, expected_model=None, ranking=False,adaptive_task=None, agent_model=None):
    """One call to the local AI for the Prompter, through the shared GPU lane: a clip being made always goes first."""
    from .. import cs_director as D
    from .. import cs_server as S
    from . import prompter as PM
    st = _ai_status()
    model = st["model"]
    if adaptive_task and not agent_model and not st["adaptive"]:
        raise RuntimeError("The local AI mode changed. Review the request again.")
    if expected_model and model != expected_model:
        raise RuntimeError("The selected local model changed. Review the request again.")
    if not st["reachable"]:
        raise RuntimeError(st["why"])
    if not st["installed"] and not agent_model and model in AD.PROFILES:
        raise RuntimeError("The chosen local director is unavailable. Check Local intelligence.")
    if not st["installed"] and not agent_model:
        raise RuntimeError(f"Install {model} in Ollama or select another local model in Settings.")
    context = 24576 if planning else 12288
    if model==LA.INKLING and not agent_model:
        system=LA.inkling_prompt(system,schema)
    predicted = 8192 if planning else 2400 if images else 3600 if creative else PM.ANSWER_TOKENS
    if PV.tokens_about(system + user) + len(images or []) * 500 + predicted > context - 512:
        raise ValueError("This request is too large for the local context. Shorten it or plan one scene at a time.")
    work="vision" if images else adaptive_task or "quick"
    if agent_model in AD.PROFILES:
        model=agent_model
    if model in AD.PROFILES and (not agent_model or agent_model in AD.PROFILES):
        ai=D.LocalAI(lane_dir=S.PROJECT_DIR,h3_busy=S._comfy_busy,model=model,timeout=2100)
        ai.chat=lambda s,u,fmt:AD.infer(model,s,u,fmt,images,work,predicted,context,ai._stop,LA.memory_snapshot)
        try:
            return ai(system,user,schema,job="Adaptive Director · "+work)
        except D.DirectorError as exc:
            raise RuntimeError("The GPU is reserved for a render. Retry after it completes.") from exc
    def call(selected):
        if selected not in LA.MODELS[:2] and not model_center.compatible(selected):
            raise RuntimeError("This tag no longer reports local chat and vision support. Choose another model.")
        ai = D.LocalAI(lane_dir=S.PROJECT_DIR, h3_busy=S._comfy_busy, model=selected, timeout=600 if planning else 300 if creative else 120)
        options=LA.inkling_options(LA.memory_snapshot()) if selected==LA.INKLING else {}
        ai.chat = lambda system, user, schema: D.ollama_chat(system, user, schema, ai.model, ai.base, ai.timeout, should_stop=ai._stop, temperature=0 if ranking else PM.TEMPERATURE, num_predict=predicted, images=images, num_ctx=context,**options)
        answer,stats=ai(system, user, schema, job="prompter")
        if selected==LA.INKLING and images:
            LA.check_inkling_evidence(answer)
        return answer,stats
    try:
        if agent_model:
            selected=model_router.agent_choice(agent_model,st,LA.memory_snapshot())
            answer,stats=call(selected)
            return answer,dict(stats,model=selected,route=dict(task=work,model=selected,reason="Selected for this message"))
        memory=LA.memory_snapshot() if st["adaptive"] and work in ("direction","reasoning","planning") else None
        return model_router.run(st,work,call,_ai_status,D.DirectorError,memory)
    except D.DirectorError as e:
        raise RuntimeError({"busy": "The GPU is busy making a clip, which always goes first. Press Refine again when it has finished.",
                            "yield": "A clip started while the local AI was writing, so it stopped to make room. Press Refine again when the clip has finished.",
                            "timeout": "The local AI took too long to answer. Press Refine again.",
                            "offline": "The local AI stopped answering. Is Ollama still running?"}.get(e.reason) or str(e))


os.makedirs(ROOT, exist_ok=True)
try:
    from .comfy_runner import ComfyRunner
    _runner = ComfyRunner(os.path.join(USER, "ai_director_studio", "authorizations.json"))
except Exception as _e:  # the pages still open; making pictures is off and says why
    print("[AI Director Studio] picture engines not available:", _e)
    _runner = None
# Claude, OpenAI and Gemini: keys in the environment only; which model is chosen, and what was spent, beside the projects folder
_cloud = PV.Cloud(PV.EnvKeys(), os.path.join(USER, "ai_director_studio", "settings.json"), os.path.join(USER, "ai_director_studio", "ai_spend.jsonl"))
web_routes.attach(PromptServer.instance.routes, {"root": ROOT, "old_dir": OLD_DIR, "resolve": resolve, "runner": _runner, "chat": _chat, "visual_chat": lambda s, u, schema, images: _chat(s, u, schema, creative=True, images=images), "creative_chat": lambda s, u, schema: _chat(s, u, schema, creative=True), "ai_status": _ai_status, "cloud": _cloud,
                                                 "center": model_center.Center(_cloud,folder_paths.models_dir,
                                                 os.environ.get("ADS_IDEOGRAM_MODELS") or os.path.join(os.path.dirname(os.path.dirname(folder_paths.base_path)), "ComfyUI-Ideogram","ComfyUI","models")),
                                                 "local_infer": _chat, "styles_user": os.path.join(USER, "ai_director_studio", "prompter_styles.json")})
