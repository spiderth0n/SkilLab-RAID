"""The same interview over HTTP, MCP and the command line."""

import io
import json
import threading
import urllib.error
import urllib.request

import pytest

from skillab_raid import Service
from skillab_raid.cli import main
from skillab_raid.http_api import make_server
from skillab_raid.mcp_server import TOOLS, serve


@pytest.fixture
def http(monkeypatch):
    srv = make_server(Service(seed=2), port=0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"

    def call(method, path, body=None, headers=None):
        req = urllib.request.Request(base + path, method=method, data=None if body is None else json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", **(headers or {})})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())
    yield call
    srv.shutdown()
    srv.server_close()


def test_http_interview(http, shop):
    assert http("GET", "/healthz")[1]["ok"]
    r = http("POST", "/v1/interviews", {"consent": True})[1]
    sid = r["session_id"]
    assert http("GET", f"/v1/interviews/{sid}/seed")[0] == 400        # not finished
    while not r["done"]:
        r = http("POST", f"/v1/interviews/{sid}/answers", {"text": shop(r["say"])})[1]
    assert r["handoff"]["router"] == "not configured" and r["next_options"]
    assert http("GET", f"/v1/interviews/{sid}")[1]["stop_reason"] == "confident"
    assert http("GET", f"/v1/interviews/{sid}/seed")[1]["style_profile"]["traits"]
    assert http("DELETE", f"/v1/interviews/{sid}")[0] == 200 and http("GET", f"/v1/interviews/{sid}")[0] == 404


def test_http_refuses_bad_calls(http):
    assert http("POST", "/v1/interviews", {"threshold": 7})[0] == 400
    assert http("POST", "/v1/interviews", [1])[0] == 400
    assert http("GET", "/nope")[0] == 404
    assert http("POST", "/v1/ved/turn", {}, {"Content-Type": "text/plain"})[0] == 415


def test_other_machines_need_a_key(monkeypatch):
    with pytest.raises(ValueError):
        make_server(Service(), host="0.0.0.0", port=0)
    monkeypatch.setenv("SKILLAB_RAID_KEY", "for-this-test")
    srv = make_server(Service(), port=0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    req = urllib.request.Request(f"http://127.0.0.1:{srv.server_address[1]}/v1/ved/turn", data=b"{}", headers={"Content-Type": "application/json"})
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(req, timeout=10)
    assert e.value.code == 401
    req.add_header("Authorization", "Bearer for-this-test")
    with urllib.request.urlopen(req, timeout=10) as r:
        assert "all right to begin" in json.loads(r.read())["say"]
    srv.shutdown()
    srv.server_close()


def test_mcp(shop):
    svc = Service(seed=2)

    def ask(method, params=None):
        out = io.StringIO()
        serve(svc, io.StringIO(json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}) + "\n"), out)
        return json.loads(out.getvalue())

    def tool(name, **a):
        res = ask("tools/call", {"name": name, "arguments": a})["result"]
        return res["isError"], (res["content"][0]["text"] if res["isError"] else json.loads(res["content"][0]["text"]))

    assert ask("initialize")["result"]["serverInfo"]["name"] == "skillab-raid"
    assert len(ask("tools/list")["result"]["tools"]) == len(TOOLS) == 6
    r = tool("raid_start", consent=True)[1]
    sid = r["session_id"]
    assert tool("raid_seed", session_id=sid)[0]
    while not r["done"]:
        r = tool("raid_answer", session_id=sid, text=shop(r["say"]))[1]
    assert tool("raid_seed", session_id=sid)[1]["confidence_score"] >= 0.8
    assert tool("raid_status", session_id=sid)[1]["stop_reason"] == "confident"
    assert tool("raid_check", record=svc.get(sid).record())[1]["verdict"] == "clean"
    assert tool("raid_forget", session_id=sid)[0] is False and tool("raid_status", session_id=sid)[0]
    assert ask("nope")["error"]["code"] == -32601


def test_cli(tmp_path, capsys, monkeypatch):
    answers = tmp_path / "answers.txt"
    answers.write_text("I put the date first and then the name of the job in my ledger.\n" * 4, encoding="utf-8")
    out = tmp_path / "seed.json"
    assert main(["talk", "--yes", "--answers", str(answers), "--out", str(out), "--seed", "1"]) == 0
    said = capsys.readouterr().out
    assert "Next options:" in said and "ledger" in said
    assert json.loads(out.read_text(encoding="utf-8"))["raid"]["stop_reason"] == "stopped by the person"
    monkeypatch.setattr("builtins.input", lambda _: "no")
    assert main(["talk"]) == 0 and "not kept anything" in capsys.readouterr().out
    rec = tmp_path / "rec.json"
    rec.write_text(json.dumps({"answers": [{"id": "a1", "text": "I use a ledger."}], "questions": [{"id": "q", "text": "Who checks your Excel?"}]}), encoding="utf-8")
    assert main(["check", str(rec)]) == 1 and '"quarantined"' in capsys.readouterr().out
    assert main([]) == 0 and "Next options:" in capsys.readouterr().out
