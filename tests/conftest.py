import os
import sys
import urllib.parse
import urllib.request

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
if HERE not in sys.path:  # test files read helpers from each other (from test_ads_cloud import ...): also when pytest is started from the repo root
    sys.path.insert(1, HERE)
FIX = os.path.join(ROOT, "tests", "fixtures")
OTHER_KEYS = ("OPENROUTER_API_KEY", "ELEVENLABS_API_KEY", "HF_TOKEN")  # the old app's: never needed by a test, never to be printed by one
THIS_COMPUTER = ("127.0.0.1", "localhost", "::1")
# The rain vision step must never find the real models from a test (they would run on the graphics card or the processor): tests
# that want it point these at the stand-in themselves.
os.environ["CS_VISION_HOME"] = os.path.join(HERE, "_no_vision_models_here")
os.environ["CS_VISION_PYTHON"] = os.path.join(HERE, "_no_vision_models_here", "python.exe")
os.environ.pop("CS_VISION_STANDIN", None)
_real_urlopen = urllib.request.urlopen


def _only_this_computer(req, *args, **kwargs):
    """urllib's urlopen for tests: a request to this computer goes through (the fake Ollama fixtures); any other is refused."""
    url = getattr(req, "full_url", None) or str(req)
    host = urllib.parse.urlsplit(url).hostname or ""
    if host in THIS_COMPUTER:
        return _real_urlopen(req, *args, **kwargs)
    raise AssertionError(f"a test tried to reach {host or 'another computer'}: a provider is never called from a test. Pass a stand-in (http=, stream=) instead of the real wire.")


@pytest.fixture(autouse=True)
def no_real_provider_and_no_windows_account(monkeypatch):
    """No test can send a paid request, read a real key, or touch the Windows account.

    The Studio's defaults are live: providers.chat falls back to the real wire, and EnvKeys() to the two functions that
    read and write HKCU\\Environment, where the owner's real key may sit. Every test today passes stand-ins; this is
    for the test that one day forgets to.
      - a request that would leave this computer raises (the one door the Studio's wire uses, urllib's urlopen; a test
        of the wire itself puts its own stand-in there);
      - the two functions that reach the Windows account work on a dict that lives for one test;
      - the key names are taken out of this process's environment, so a real key that pytest inherited can neither be
        used nor be printed by a failing assertion.
    -> {"account": the stand-in account, "real": the two real functions, for the one test that drives them through a
    fake winreg}."""
    monkeypatch.setattr(urllib.request, "urlopen", _only_this_computer)
    for name in OTHER_KEYS:
        monkeypatch.delenv(name, raising=False)
    try:
        from ads import providers as PV
    except Exception:  # a test of the old app on a machine where the Studio's modules cannot be read
        yield {"account": {}, "real": {}}
        return
    account = {}

    def fake_env(name, value):
        if value is None:
            account.pop(name, None)
        else:
            account[name] = value
        return True

    real = {"env": PV._windows_env, "env_read": PV._windows_env_read}
    monkeypatch.setattr(PV, "_windows_env", fake_env)
    monkeypatch.setattr(PV, "_windows_env_read", lambda name: account.get(name, ""))
    for name in [n for meta in PV.PROVIDERS.values() for n in meta["env"]]:
        monkeypatch.delenv(name, raising=False)
    yield {"account": account, "real": real}
