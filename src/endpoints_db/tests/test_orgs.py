import pytest
from httpx import AsyncClient

from tests.conftest import RUN_PAYLOAD, SUBMISSION_PAYLOAD

USER_ALICE = "u_alice"
USER_BOB = "u_bob"
AUTH_ALICE = {"X-User-Id": USER_ALICE}
AUTH_BOB = {"X-User-Id": USER_BOB}
ORG = "ACME"


# ── Helpers ───────────────────────────────────────────────────────────────────

async def add_member(client: AsyncClient, user_id: str, organization: str = ORG):
    res = await client.post("/users/", json={"user_id": user_id, "organization": organization})
    assert res.status_code == 201, res.text


async def create_run(client: AsyncClient, user_id: str = USER_ALICE) -> str:
    # user must already be registered via add_member before calling this
    res = await client.post("/runs", params={"user_id": user_id}, json=RUN_PAYLOAD)
    assert res.status_code == 201, res.text
    return res.json()["id"]


async def create_submission(client: AsyncClient, user_id: str = USER_ALICE) -> str:
    run_id = await create_run(client, user_id=user_id)
    payload = {**SUBMISSION_PAYLOAD, "run_ids": [run_id]}
    res = await client.post("/submissions", params={"user_id": user_id}, json=payload)
    assert res.status_code == 201, res.text
    return res.json()["id"]


# ── POST /users/ ──────────────────────────────────────────────────────────────

class TestCreateUser:
    async def test_happy_path(self, client: AsyncClient):
        res = await client.post("/users/", json={"user_id": USER_ALICE, "organization": ORG})
        assert res.status_code == 201
        data = res.json()
        assert data["user_id"] == USER_ALICE
        assert data["organization"] == ORG

    async def test_duplicate_returns_409(self, client: AsyncClient):
        await add_member(client, USER_ALICE)
        res = await client.post("/users/", json={"user_id": USER_ALICE, "organization": ORG})
        assert res.status_code == 409

    async def test_same_user_different_org(self, client: AsyncClient):
        await add_member(client, USER_ALICE, organization="OrgA")
        res = await client.post("/users/", json={"user_id": USER_ALICE, "organization": "OrgB"})
        assert res.status_code == 201


# ── GET /users?organization= ──────────────────────────────────────────────────

class TestListUsers:
    async def test_lists_members(self, client: AsyncClient):
        await add_member(client, USER_ALICE)
        await add_member(client, USER_BOB)
        res = await client.get("/users/", params={"organization": ORG})
        assert res.status_code == 200
        ids = [u["user_id"] for u in res.json()]
        assert USER_ALICE in ids
        assert USER_BOB in ids

    async def test_empty_org_returns_empty_list(self, client: AsyncClient):
        res = await client.get("/users/", params={"organization": "NONEXISTENT"})
        assert res.status_code == 200
        assert res.json() == []

    async def test_missing_organization_param(self, client: AsyncClient):
        res = await client.get("/users/")
        assert res.status_code == 422


# ── DELETE /submitters ────────────────────────────────────────────────────────

class TestRemoveUser:
    async def test_happy_path(self, client: AsyncClient):
        await add_member(client, USER_ALICE)
        res = await client.delete("/orgs/",
                                  params={"user_id": USER_ALICE, "organization": ORG})
        assert res.status_code == 200
        assert res.json()["status"] == "ok"

    async def test_not_found_returns_404(self, client: AsyncClient):
        res = await client.delete("/orgs/",
                                  params={"user_id": "nobody", "organization": ORG})
        assert res.status_code == 404

    async def test_remove_does_not_affect_other_members(self, client: AsyncClient):
        await add_member(client, USER_ALICE)
        await add_member(client, USER_BOB)
        await client.delete("/orgs/",
                            params={"user_id": USER_ALICE, "organization": ORG})
        res = await client.get("/users/", params={"organization": ORG})
        ids = [u["user_id"] for u in res.json()]
        assert USER_BOB in ids
        assert USER_ALICE not in ids


# ── GET /orgs/{organization}/runs ─────────────────────────────────────────────

class TestOrgRuns:
    async def test_member_sees_all_org_runs(self, client: AsyncClient):
        await add_member(client, USER_ALICE)
        await add_member(client, USER_BOB)
        await create_run(client, user_id=USER_ALICE)
        await create_run(client, user_id=USER_BOB)

        res = await client.get(f"/orgs/{ORG}/runs", headers=AUTH_ALICE)
        assert res.status_code == 200
        assert len(res.json()) == 2

    async def test_returns_run_summary_fields(self, client: AsyncClient):
        await add_member(client, USER_ALICE)
        await create_run(client, user_id=USER_ALICE)

        item = (await client.get(f"/orgs/{ORG}/runs", headers=AUTH_ALICE)).json()[0]
        assert set(item.keys()) == {"id", "model", "concurrency", "started_at", "finished_at"}

    async def test_non_member_forbidden(self, client: AsyncClient):
        await add_member(client, USER_ALICE)
        res = await client.get(f"/orgs/{ORG}/runs", headers=AUTH_BOB)
        assert res.status_code == 403

    async def test_missing_auth_header(self, client: AsyncClient):
        await add_member(client, USER_ALICE)
        res = await client.get(f"/orgs/{ORG}/runs")
        assert res.status_code == 422

    async def test_org_not_found(self, client: AsyncClient):
        res = await client.get("/orgs/NONEXISTENT_ORG/runs", headers=AUTH_ALICE)
        assert res.status_code == 404

    async def test_excludes_runs_outside_org(self, client: AsyncClient):
        await add_member(client, USER_ALICE)
        await add_member(client, USER_BOB, organization="OTHER_ORG")  # registered but not in ACME
        await create_run(client, user_id=USER_ALICE)
        await create_run(client, user_id=USER_BOB)

        res = await client.get(f"/orgs/{ORG}/runs", headers=AUTH_ALICE)
        assert len(res.json()) == 1

    async def test_empty_org_returns_empty_list(self, client: AsyncClient):
        await add_member(client, USER_ALICE)
        res = await client.get(f"/orgs/{ORG}/runs", headers=AUTH_ALICE)
        assert res.status_code == 200
        assert res.json() == []


# ── GET /orgs/{organization}/submissions ─────────────────────────────────────

class TestOrgSubmissions:
    async def test_member_sees_all_org_submissions(self, client: AsyncClient):
        await add_member(client, USER_ALICE)
        await add_member(client, USER_BOB)
        await create_submission(client, user_id=USER_ALICE)
        await create_submission(client, user_id=USER_BOB)

        res = await client.get(f"/orgs/{ORG}/submissions", headers=AUTH_ALICE)
        assert res.status_code == 200
        assert len(res.json()) == 2

    async def test_non_member_forbidden(self, client: AsyncClient):
        await add_member(client, USER_ALICE)
        res = await client.get(f"/orgs/{ORG}/submissions", headers=AUTH_BOB)
        assert res.status_code == 403

    async def test_org_not_found(self, client: AsyncClient):
        res = await client.get("/orgs/NONEXISTENT_ORG/submissions", headers=AUTH_ALICE)
        assert res.status_code == 404

    async def test_excludes_submissions_outside_org(self, client: AsyncClient):
        await add_member(client, USER_ALICE)
        await add_member(client, USER_BOB, organization="OTHER_ORG")
        await create_submission(client, user_id=USER_ALICE)
        await create_submission(client, user_id=USER_BOB)  # not in ACME

        res = await client.get(f"/orgs/{ORG}/submissions", headers=AUTH_ALICE)
        assert len(res.json()) == 1

    async def test_empty_org_returns_empty_list(self, client: AsyncClient):
        await add_member(client, USER_ALICE)
        res = await client.get(f"/orgs/{ORG}/submissions", headers=AUTH_ALICE)
        assert res.status_code == 200
        assert res.json() == []
