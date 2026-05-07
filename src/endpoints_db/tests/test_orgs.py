import uuid

import pytest
from httpx import AsyncClient

from tests.conftest import RUN_PAYLOAD, SUBMISSION_PAYLOAD

# UUID-format user IDs so they can be stored in Submitter.user_id (UUID[])
# and still match Run/Submission.user_id (TEXT) when cast to string.
USER_ALICE = "aaaaaaaa-0000-0000-0000-000000000001"
USER_BOB = "bbbbbbbb-0000-0000-0000-000000000002"
AUTH_ALICE = {"X-User-Id": USER_ALICE}
AUTH_BOB = {"X-User-Id": USER_BOB}


# ── Helpers ───────────────────────────────────────────────────────────────────

async def create_org(db_session, user_ids: list[str], organization: str = "ACME") -> uuid.UUID:
    from app.models import Submitter
    org = Submitter(user_id=[uuid.UUID(uid) for uid in user_ids], organization=organization)
    db_session.add(org)
    await db_session.commit()
    await db_session.refresh(org)
    return org.id


async def create_run(client: AsyncClient, user_id: str = USER_ALICE) -> str:
    res = await client.post("/runs", params={"user_id": user_id}, json=RUN_PAYLOAD)
    assert res.status_code == 201, res.text
    return res.json()["id"]


async def create_submission(client: AsyncClient, user_id: str = USER_ALICE) -> str:
    run_id = await create_run(client, user_id=user_id)
    payload = {**SUBMISSION_PAYLOAD, "run_ids": [run_id]}
    res = await client.post("/submissions", params={"user_id": user_id}, json=payload)
    assert res.status_code == 201, res.text
    return res.json()["id"]


# ── GET /orgs/{org_id}/runs ───────────────────────────────────────────────────

class TestOrgRuns:
    async def test_member_sees_all_org_runs(self, client: AsyncClient, db_session):
        org_id = await create_org(db_session, [USER_ALICE, USER_BOB])
        await create_run(client, user_id=USER_ALICE)
        await create_run(client, user_id=USER_BOB)

        res = await client.get(f"/orgs/{org_id}/runs", headers=AUTH_ALICE)
        assert res.status_code == 200
        assert len(res.json()) == 2

    async def test_returns_run_summary_fields(self, client: AsyncClient, db_session):
        org_id = await create_org(db_session, [USER_ALICE])
        await create_run(client, user_id=USER_ALICE)

        item = (await client.get(f"/orgs/{org_id}/runs", headers=AUTH_ALICE)).json()[0]
        assert set(item.keys()) == {"id", "model", "concurrency", "started_at", "finished_at"}

    async def test_non_member_forbidden(self, client: AsyncClient, db_session):
        org_id = await create_org(db_session, [USER_ALICE])
        res = await client.get(f"/orgs/{org_id}/runs", headers=AUTH_BOB)
        assert res.status_code == 403

    async def test_missing_auth_header(self, client: AsyncClient, db_session):
        org_id = await create_org(db_session, [USER_ALICE])
        res = await client.get(f"/orgs/{org_id}/runs")
        assert res.status_code == 422

    async def test_org_not_found(self, client: AsyncClient):
        res = await client.get(f"/orgs/{uuid.uuid4()}/runs", headers=AUTH_ALICE)
        assert res.status_code == 404

    async def test_excludes_runs_outside_org(self, client: AsyncClient, db_session):
        org_id = await create_org(db_session, [USER_ALICE])
        await create_run(client, user_id=USER_ALICE)
        await create_run(client, user_id=USER_BOB)  # not in org

        res = await client.get(f"/orgs/{org_id}/runs", headers=AUTH_ALICE)
        assert len(res.json()) == 1

    async def test_empty_org_returns_empty_list(self, client: AsyncClient, db_session):
        org_id = await create_org(db_session, [USER_ALICE])
        res = await client.get(f"/orgs/{org_id}/runs", headers=AUTH_ALICE)
        assert res.status_code == 200
        assert res.json() == []


# ── GET /orgs/{org_id}/submissions ───────────────────────────────────────────

class TestOrgSubmissions:
    async def test_member_sees_all_org_submissions(self, client: AsyncClient, db_session):
        org_id = await create_org(db_session, [USER_ALICE, USER_BOB])
        await create_submission(client, user_id=USER_ALICE)
        await create_submission(client, user_id=USER_BOB)

        res = await client.get(f"/orgs/{org_id}/submissions", headers=AUTH_ALICE)
        assert res.status_code == 200
        assert len(res.json()) == 2

    async def test_non_member_forbidden(self, client: AsyncClient, db_session):
        org_id = await create_org(db_session, [USER_ALICE])
        res = await client.get(f"/orgs/{org_id}/submissions", headers=AUTH_BOB)
        assert res.status_code == 403

    async def test_org_not_found(self, client: AsyncClient):
        res = await client.get(f"/orgs/{uuid.uuid4()}/submissions", headers=AUTH_ALICE)
        assert res.status_code == 404

    async def test_excludes_submissions_outside_org(self, client: AsyncClient, db_session):
        org_id = await create_org(db_session, [USER_ALICE])
        await create_submission(client, user_id=USER_ALICE)
        await create_submission(client, user_id=USER_BOB)  # not in org

        res = await client.get(f"/orgs/{org_id}/submissions", headers=AUTH_ALICE)
        assert len(res.json()) == 1

    async def test_empty_org_returns_empty_list(self, client: AsyncClient, db_session):
        org_id = await create_org(db_session, [USER_ALICE])
        res = await client.get(f"/orgs/{org_id}/submissions", headers=AUTH_ALICE)
        assert res.status_code == 200
        assert res.json() == []
