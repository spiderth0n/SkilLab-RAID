"""Ved -> RAID -> modulator -> Router -> Firebox, with real code at every step and real HTTP between them.

What is not real here: the person (scripted), the sound (Ved's say and listen are plain functions), the model (the Router's
fake provider) and the VM (skillab_firebox.testing.FakePyro, a temp folder instead of KVM).
Needs SkilLab-Router and SkilLab-Firebox installed and a SkilLab-Ved checkout; it is skipped without them.
"""

import importlib.util
import json
import os
import socket
import sys
import threading
import time
import urllib.request
from pathlib import Path

import pytest

from skillab_raid import Service
from skillab_raid.http_api import make_server

ROOT = Path(__file__).resolve().parents[1]


def _ved():
    for p in (os.environ.get("SKILLAB_VED_PATH"), ROOT.parent / "SkilLab-Ved", ROOT.parent / "Ved"):
        f = Path(p or "missing") / "src" / "ultron" / "speech" / "raid_interview.py"
        if f.is_file():
            src = str(f.parents[2])
            if src not in sys.path:
                sys.path.append(src)  # the module imports other ultron modules
            spec = importlib.util.spec_from_file_location("ved_raid_interview", f)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod
    if os.environ.get("SKILLAB_RAID_REQUIRE_CHAIN"):
        pytest.fail("no SkilLab-Ved checkout")
    pytest.skip("no SkilLab-Ved checkout (set SKILLAB_VED_PATH)")


def _post(url, body):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def test_the_whole_chain(shop, home, monkeypatch):
    ved = _ved()
    if not os.environ.get("SKILLAB_RAID_REQUIRE_CHAIN"):
        pytest.importorskip("skillab_router")
        pytest.importorskip("skillab_firebox")
    import uvicorn
    from skillab_firebox import FireboxBlocked, FireboxConfig, FireboxError, FireboxRuntime, SecretProxy
    from skillab_firebox.testing import FakePyro
    from skillab_router import Router, RouterConfig, runtimes
    from skillab_router.api import create_app
    from skillab_router.firebox_runtime import FireboxRouterRuntime
    from skillab_router.styletwin import REVIEW

    # a fake VM host behind the real Firebox runtime
    pyro = FakePyro()
    proxy = SecretProxy("127.0.0.1", 0).start()
    config = FireboxConfig(pyro_url="http://pyro.invalid", pyro_api_key="pk_test", image="minimal", ttl=60, proxy_bind="127.0.0.1", proxy_port=0,
                           proxy_guest_host="127.0.0.1", malskill="stub", lockdown=False)
    box = FireboxRuntime(config, client_factory=lambda: pyro, proxy=proxy)
    runtimes.register_runtime("firebox", lambda: FireboxRouterRuntime(box, (FireboxError,), FireboxBlocked))

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    router = Router(RouterConfig(provider="fake", persist_sessions=False))
    web = uvicorn.Server(uvicorn.Config(create_app(router), host="127.0.0.1", port=port, log_level="error"))
    threading.Thread(target=web.run, daemon=True).start()
    for _ in range(200):
        if web.started:
            break
        time.sleep(0.05)
    router_url = f"http://127.0.0.1:{port}"
    svc = Service(router_url=router_url, seed=11)
    raid = make_server(svc, port=0)
    threading.Thread(target=raid.serve_forever, daemon=True).start()
    try:
        # 1. Ved reads out what RAID sends and passes the answers back
        seen, heard = [], []
        client = ved.RaidClient(f"http://127.0.0.1:{raid.server_address[1]}")

        def turn(text="", session_id=None):
            seen.append(client.turn(text, session_id))
            return seen[-1]

        sid = ved.run_interview(turn, heard.append, lambda: "yes" if "all right to begin" in heard[-1] else shop(heard[-1]))
        assert all(set(r) == {"session_id", "say", "done"} for r in seen)      # no checklist, no confidence
        assert heard == [r["say"] for r in seen]

        # 2. RAID stopped on confidence
        st = svc.status(sid)
        assert st["stop_reason"] == "confident" and 15 <= st["answers"] <= 25

        # 3. the modulator's profile and vector are what the Router now holds
        seed = svc.seed(sid)
        dash = json.loads(urllib.request.urlopen(router_url + "/v1/style-twin/dashboard", timeout=10).read())
        assert dash["style_profile"]["traits"] == seed["style_profile"]["traits"] and dash["proficiency_vector"] == seed["proficiency_vector"]
        assert dash["personal_keywords"] == seed["personal_keywords"] and "ledger" in seed["personal_keywords"]

        # 4. nothing goes into a VM before the person has looked at the profile
        ask = {"request": "Create an incident postmortem", "clarify": False, "runtime": "firebox"}
        assert "style_profile" not in _post(router_url + "/v1/route", ask)["sandbox"]
        _post(router_url + "/v1/style-twin/review", {"confirm": True})

        # 5. the next VM has it before the skill's own files arrive
        pyro.log.clear()
        res = _post(router_url + "/v1/route", ask)
        assert res["status"] in ("ok", "healed") and res["sandbox"]["destroyed"] is True
        assert res["sandbox"]["style_profile"]["profile_id"] == seed["style_profile"]["profile_id"]
        writes = [e for e in pyro.log if e["op"] == "write"]
        assert [w["path"] for w in writes][:2] == ["/firebox/profile/style-profile.json", "/firebox/skill/SKILL.md"]
        inside = json.loads(writes[0]["content"])
        assert inside["style_profile"]["traits"] == seed["style_profile"]["traits"]
        assert inside["proficiency_vector"] == seed["proficiency_vector"] and inside["personal_keywords"] == seed["personal_keywords"]
        assert not any(a in writes[0]["content"] for a in svc.get(sid).answers.values())       # labels only, no answers

        # 6. policy off keeps it out again
        _post(router_url + "/v1/style-twin/review", {"runtime_policy": "off"})
        assert "style_profile" not in _post(router_url + "/v1/route", ask)["sandbox"]
    finally:
        raid.shutdown()
        raid.server_close()
        web.should_exit = True
        proxy.stop()
        REVIEW.reset()
        runtimes.register_runtime("firebox", runtimes._firebox)
