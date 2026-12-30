"""Resume Decryptor: requester-only authorization, listed public links only, provenance, modulator-compatible seed."""

import base64
import io
import json
import threading
import urllib.request
import zipfile
import zlib

import pytest

from skillab_raid import decrypt_resume
from skillab_raid import resume_decryptor as rd

RESUME = """Jordan Sample | jordan.sample@example.com | github.com/jordan-sample-example
Data Analyst, Northwind Books, 2021-2025
- Built SQL dashboards for the sales team.
- Wrote short weekly reports in plain English.
Junior Analyst, Contoso Retail, 2019-2021
- Cleaned sales data in Excel.
Skills: SQL, Python, Excel
"""


def docx_bytes(text, link=None):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        body = "".join(f"<w:p><w:r><w:t>{line}</w:t></w:r></w:p>" for line in text.splitlines())
        z.writestr("word/document.xml", f'<w:document xmlns:w="x"><w:body>{body}</w:body></w:document>')
        if link:
            z.writestr("word/_rels/document.xml.rels", f'<Relationships><Relationship Id="rId5" Target="{link}" TargetMode="External"/></Relationships>')
    return buf.getvalue()


def pdf_bytes(text):
    content = "BT /F1 12 Tf 50 750 Td " + " ".join(f"({line}) Tj 0 -14 Td" for line in text.splitlines()) + " ET"
    c = zlib.compress(content.encode("latin-1"))
    return b"%PDF-1.4\n1 0 obj\n<< /Length " + str(len(c)).encode() + b" /Filter /FlateDecode >>\nstream\n" + c + b"\nendstream\nendobj\n%%EOF\n"


def test_requester_authorization_is_required_and_nothing_is_read_before_it():
    for flag in (False, None, "yes", 1):
        out = decrypt_resume(RESUME, authorized=flag)
        assert out["status"] == "needs_authorization" and "authorized to process" in out["say"]
        assert out["say"].startswith("Summary:") and "Verdict: WAITING FOR YOUR CONFIRMATION" in out["say"]
    assert decrypt_resume(RESUME, authorized=True)["status"] == "seed"


def test_no_resume_owner_consent_anywhere():
    seed = decrypt_resume(RESUME, authorized=True, fetch=False)["seed"]
    assert seed["resume_decryptor"]["authorization"]["by"] == "requester"
    blob = json.dumps(seed).lower()
    assert "owner consent" not in blob and "owner's consent" not in blob


@pytest.mark.parametrize("data,name,kind", [(RESUME.encode(), "r.txt", "text"), (docx_bytes(RESUME), "r.docx", "docx"),
                                            (pdf_bytes(RESUME), "r.pdf", "pdf")])
def test_text_pdf_and_docx(data, name, kind):
    seed = decrypt_resume(data, authorized=True, fetch=False, filename=name)["seed"]
    assert seed["resume_decryptor"]["resume_kind"] == kind
    assert [s["skill"] for s in seed["resume_decryptor"]["persona"]["skills"]][:1] == ["SQL"]


def test_docx_hyperlink_counts_as_listed(tmp_path):
    p = tmp_path / "r.docx"
    p.write_bytes(docx_bytes(RESUME, "https://jordan-sample-example.dev/"))
    links = decrypt_resume(p, authorized=True, fetch=False)["seed"]["resume_decryptor"]["listed_links"]
    assert [x["url"] for x in links] == ["https://github.com/jordan-sample-example", "https://jordan-sample-example.dev/"]


def test_only_listed_links_are_read_and_walls_are_skipped():
    asked = []

    def fetcher(url):
        asked.append(url)
        return {"status": "read", "text": "Jordan Sample. I use Docker and Kubernetes. See also https://not-listed.example/secret"}

    text = RESUME + "LinkedIn: linkedin.com/in/jordan-sample-example\n"
    print("LINKS", rd.listed_links(text.split("\n")), repr(text[-60:]))
    def either(u):
        if "github" in u:
            return fetcher(u)
        asked.append(u)
        return {"status": "skipped", "why": "the page asks for a login"}

    seed = decrypt_resume(text, authorized=True, fetcher=either)["seed"]
    assert asked == ["https://github.com/jordan-sample-example", "https://linkedin.com/in/jordan-sample-example"]
    links = seed["resume_decryptor"]["listed_links"]
    assert [x["status"] for x in links] == ["read", "skipped"]
    docker = next(s for s in seed["resume_decryptor"]["persona"]["skills"] if s["skill"] == "Docker")
    assert docker["provenance"]["ref"] == "link https://github.com/jordan-sample-example"
    assert "not-listed" not in json.dumps(seed["resume_decryptor"]["listed_links"])


def test_private_addresses_are_not_fetched():
    assert rd.fetch_public("http://127.0.0.1:9/")["status"] == "skipped"
    assert rd.fetch_public("file:///etc/passwd")["status"] == "skipped"


def test_every_trait_is_traced_and_the_email_is_not_a_link():
    seed = decrypt_resume(RESUME, authorized=True, fetch=False)["seed"]
    p = seed["resume_decryptor"]["persona"]
    traits = [*p["skills"], *p["experience_patterns"], *p["communication_style"], *p["career_trajectory"]["roles"]]
    assert traits and all(t["provenance"]["ref"].startswith(("resume line ", "link ")) for t in traits)
    assert all(s["provenance"]["item_ref"].startswith("resume line ") for s in seed["signals"])
    assert [x["url"] for x in seed["resume_decryptor"]["listed_links"]] == ["https://github.com/jordan-sample-example"]
    assert "Junior Analyst" in p["career_trajectory"]["path"] and "Data Analyst" in p["career_trajectory"]["path"]


def test_seed_matches_the_modulator_and_the_router(tmp_path):
    from styletwin import modulator

    seed = decrypt_resume(RESUME, authorized=True, fetch=False)["seed"]
    fresh = modulator.modulate(seed["signals"])
    assert set(fresh["proficiency_vector"]["scores"]) == set(seed["proficiency_vector"]["scores"])
    assert [t["kind"] for t in fresh["style_profile"]["traits"]] == [t["kind"] for t in seed["style_profile"]["traits"]]
    router = pytest.importorskip("skillab_router.styletwin")
    norm = router.validate_profile(seed)
    assert norm["style_profile"]["profile_id"] == seed["style_profile"]["profile_id"]


def test_http_and_mcp_doors():
    from skillab_raid import mcp_server
    from skillab_raid.http_api import make_server
    from skillab_raid.service import Service

    srv = make_server(Service(), port=0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{srv.server_address[1]}/v1/resume-decryptor"

        def post(body):
            req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
            return json.loads(urllib.request.urlopen(req).read())

        assert post({"text": RESUME})["status"] == "needs_authorization"
        assert post({"authorized": True, "content_base64": base64.b64encode(pdf_bytes(RESUME)).decode(), "filename": "r.pdf"})["verdict"] == "PROFILE BUILT"
    finally:
        srv.shutdown()
        srv.server_close()
    svc = Service()
    assert mcp_server.call(svc, "raid_resume_decryptor", {"text": RESUME})["status"] == "needs_authorization"
    assert mcp_server.call(svc, "raid_resume_decryptor", {"authorized": True, "text": RESUME})["verdict"] == "PROFILE BUILT"


def test_reply_is_conversational():
    say = decrypt_resume(RESUME, authorized=True, fetch=False)["say"]
    assert say.startswith("Summary:") and "\nNext options:\n1. " in say


def test_robots_txt_is_respected(monkeypatch):
    seen = []

    def fake(url, timeout=10.0):
        seen.append(url)
        return not url.startswith("https://blocked.example")

    monkeypatch.setattr(rd, "robots_allows", fake)
    monkeypatch.setattr(rd, "_public", lambda host: True)
    out = rd.fetch_public("https://blocked.example/jordan")
    assert out["status"] == "skipped" and "robots.txt" in out["why"]


def test_name_and_rubric_lines_are_rendered():
    say = decrypt_resume(RESUME, authorized=True, fetch=False)["say"]
    assert "for Jordan Sample (resume line 1)" in say
    assert "Experience patterns: Built SQL dashboards for the sales team (resume line 3)" in say
    assert "Public links listed on the resume: https://github.com/jordan-sample-example" in say
