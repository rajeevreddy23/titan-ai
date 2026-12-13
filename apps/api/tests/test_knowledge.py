"""Knowledge Center: ingestion of each format, scoped search, memory tools, isolation."""

import io
import json

from app.db import get_pool
from app.knowledge.extract import chunk
from app.knowledge.tools import knowledge_search, remember
from app.tools.base import ToolContext, ToolError
from app.worker import drain
from tests.test_engine import setup_org


async def org_id(slug):
    async with get_pool().acquire() as conn:
        return await conn.fetchval("select id::text from public.organizations where slug = $1", slug)


def docx_bytes(text):
    import docx

    d = docx.Document()
    d.add_paragraph(text)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def pdf_bytes(text):
    from fpdf import FPDF

    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=12)
    pdf.multi_cell(0, 8, text)
    return bytes(pdf.output())


async def test_ingest_formats_and_search(client, make_user):
    owner, slug = await setup_org(client, make_user)
    base = f"/organizations/{slug}/knowledge"
    files = {
        "refund-policy.docx": (docx_bytes("Refunds are issued within 14 days of purchase."), None),
        "pricing.pdf": (pdf_bytes("The Pro plan costs 49 dollars per seat per month."), "application/pdf"),
        "regions.csv": (b"region,revenue\nNorth,1200\nSouth,900\n", "text/csv"),
        "notes.md": (
            b"# Onboarding\n\nNew customers get a kickoff call with the success team.",
            "text/markdown",
        ),
        "binary.exe": (b"MZ\x00\x01", "application/octet-stream"),
    }
    for name, (data, mime) in files.items():
        resp = await client.post(
            f"{base}/upload",
            files={
                "file": (
                    name,
                    data,
                    mime or "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
            data={"scope": "organization"},
            headers=owner.headers,
        )
        assert resp.status_code == 201, resp.text
        assert resp.json()["status"] == "pending"
    resp = await client.post(
        f"{base}/sources",
        json={
            "kind": "text",
            "name": "Escalations",
            "content": "Escalate outages to the on-call engineer immediately.",
        },
        headers=owner.headers,
    )
    assert resp.status_code == 201
    resp = await client.post(
        f"{base}/sources", json={"kind": "url", "url": "http://127.0.0.1:8000/health"}, headers=owner.headers
    )
    assert resp.status_code == 201
    await drain(get_pool())

    listing = (await client.get(f"{base}/sources", headers=owner.headers)).json()
    assert listing["semantic_search"] is False
    by_name = {s["name"]: s for s in listing["items"]}
    for name in ("refund-policy.docx", "pricing.pdf", "regions.csv", "notes.md", "Escalations"):
        assert by_name[name]["status"] == "ready", by_name[name]
        assert by_name[name]["chunk_count"] >= 1 and by_name[name]["embedded"] is False
    assert by_name["binary.exe"]["status"] == "failed" and "Unsupported" in by_name["binary.exe"]["error"]
    url_source = next(s for s in listing["items"] if s["kind"] == "url")
    assert url_source["status"] == "failed" and "private" in url_source["error"]

    for query, expected in (
        ("refund", "refund-policy.docx"),
        ("Pro plan seat", "pricing.pdf"),
        ("North revenue", "regions.csv"),
        ("kickoff call", "notes.md"),
        ("outage", "Escalations"),
    ):
        found = (await client.get(f"{base}/search", params={"q": query}, headers=owner.headers)).json()
        assert found["mode"] == "keyword"
        assert found["results"] and found["results"][0]["source"] == expected, (query, found)

    detail = (
        await client.get(f"{base}/sources/{by_name['pricing.pdf']['id']}", headers=owner.headers)
    ).json()
    assert "49 dollars" in detail["chunks"][0]["content"]

    resp = await client.delete(f"{base}/sources/{by_name['notes.md']['id']}", headers=owner.headers)
    assert resp.status_code == 204
    found = (await client.get(f"{base}/search", params={"q": "kickoff"}, headers=owner.headers)).json()
    assert found["results"] == []


async def test_scopes_and_isolation(client, make_user):
    owner, slug = await setup_org(client, make_user)
    member = await make_user()
    invite = (
        await client.post(
            f"/organizations/{slug}/invitations",
            json={"email": member.email, "role": "employee"},
            headers=owner.headers,
        )
    ).json()
    await client.post(
        "/invitations/accept", json={"token": invite["accept_url"].rsplit("/", 1)[1]}, headers=member.headers
    )
    base = f"/organizations/{slug}/knowledge"
    # Employees cannot add organization-wide knowledge, but can add their own.
    resp = await client.post(
        f"{base}/sources", json={"kind": "text", "content": "org secret zebra"}, headers=member.headers
    )
    assert resp.status_code == 403
    resp = await client.post(
        f"{base}/sources",
        json={"kind": "text", "content": "personal zebra notes", "scope": "user"},
        headers=member.headers,
    )
    assert resp.status_code == 201
    await drain(get_pool())
    assert (await client.get(f"{base}/search", params={"q": "zebra"}, headers=member.headers)).json()[
        "results"
    ]
    # The owner cannot see the member's personal source.
    assert (await client.get(f"{base}/search", params={"q": "zebra"}, headers=owner.headers)).json()[
        "results"
    ] == []
    assert all(
        s["scope"] != "user"
        for s in (await client.get(f"{base}/sources", headers=owner.headers)).json()["items"]
    )

    # Another organization sees nothing.
    other, other_slug = await setup_org(client, make_user)
    resp = await client.get(
        f"/organizations/{other_slug}/knowledge/search", params={"q": "zebra"}, headers=other.headers
    )
    assert resp.json()["results"] == []
    resp = await client.get(f"{base}/sources", headers=other.headers)
    assert resp.status_code == 404


async def test_agent_tools_respect_scopes(client, make_user):
    owner, slug = await setup_org(client, make_user)
    base = f"/organizations/{slug}/knowledge"
    project = (
        await client.post(f"/organizations/{slug}/projects", json={"name": "Apollo"}, headers=owner.headers)
    ).json()
    await client.post(
        f"{base}/sources",
        json={"kind": "text", "content": "Company holiday is in December."},
        headers=owner.headers,
    )
    await client.post(
        f"{base}/sources",
        json={
            "kind": "text",
            "content": "Apollo launch date is March 3.",
            "scope": "project",
            "project_id": project["id"],
        },
        headers=owner.headers,
    )
    await drain(get_pool())
    oid = await org_id(slug)

    def ctx(scopes, project_id=None):
        return ToolContext(
            pool=get_pool(),
            organization_id=oid,
            task_id="00000000-0000-0000-0000-000000000000",
            root_task_id=None,
            project_id=project_id,
            agent_id=None,
            agent_name="Tester",
            knowledge_scopes=scopes,
        )

    org_only = json.loads(await knowledge_search(ctx(["organization"]), {"query": "Apollo launch"}))
    assert org_only["results"] == []
    with_project = json.loads(
        await knowledge_search(ctx(["organization", "project"], project["id"]), {"query": "Apollo launch"})
    )
    assert "March 3" in with_project["results"][0]["content"]

    try:
        await remember(ctx(["organization"]), {"content": "x", "scope": "project"})
        raise AssertionError("expected scope error")
    except ToolError:
        pass
    assert "Saved" in await remember(
        ctx(["organization"]), {"content": "Customers prefer weekly summaries.", "scope": "organization"}
    )
    found = json.loads(await knowledge_search(ctx(["organization"]), {"query": "weekly summaries"}))
    assert found["memories"] and "weekly" in found["memories"][0]["content"]
    memory = (await client.get(f"/organizations/{slug}/memory", headers=owner.headers)).json()
    assert memory[0]["content"] == "Customers prefer weekly summaries."


def test_chunking_keeps_order_and_bounds():
    text = "\n\n".join(f"Paragraph {i} " + "word " * 80 for i in range(30))
    pieces = chunk(text, size=1200, overlap=200)
    assert len(pieces) > 5
    assert all(len(p) <= 1400 for p in pieces)
    assert pieces[0].startswith("Paragraph 0") and "Paragraph 29" in pieces[-1]
