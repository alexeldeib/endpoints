from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require_user
from app.database import get_db
from app.models import Org, Run, Submission
from app.schemas import RunSummary, SubmissionOut, UserCreate, UserOut

users_router = APIRouter(prefix="/users", tags=["users"])
submitters_router = APIRouter(prefix="/orgs", tags=["orgs"])
orgs_router = APIRouter(prefix="/orgs", tags=["orgs"])


# ── User / org membership CRUD ────────────────────────────────────────────────

@users_router.post("/", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def create_user(body: UserCreate, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Org).where(Org.org_name == body.organization))
    org = result.scalar_one_or_none()

    if org is None:
        db.add(Org(org_name=body.organization, user_ids=[body.user_id]))
    else:
        if body.user_id in org.user_ids:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                                detail="User already belongs to this organization")
        new_ids = list(org.user_ids) + [body.user_id]
        await db.execute(
            update(Org).where(Org.org_id == org.org_id).values(user_ids=new_ids)
        )

    await db.commit()
    return UserOut(user_id=body.user_id, organization=body.organization)


@users_router.get("/", response_model=list[UserOut])
async def list_users(
    organization: str = Query(..., description="Organization name"),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Org).where(Org.org_name == organization))
    org = result.scalar_one_or_none()
    if org is None:
        return []
    return [UserOut(user_id=uid, organization=organization) for uid in org.user_ids]


@submitters_router.delete("/")
async def remove_user(
    user_id: str = Query(...),
    organization: str = Query(...),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Org).where(Org.org_name == organization))
    org = result.scalar_one_or_none()
    if org is None or user_id not in org.user_ids:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                            detail="User is not a member of this organization")
    new_ids = [uid for uid in org.user_ids if uid != user_id]
    await db.execute(
        update(Org).where(Org.org_id == org.org_id).values(user_ids=new_ids)
    )
    await db.commit()
    return {"status": "ok"}


# ── Org-scoped run / submission listing ───────────────────────────────────────

async def _check_membership(organization: str, current_user: str, db: AsyncSession) -> list[str]:
    """Return all member user_ids for the org, raising 404/403 as needed."""
    result = await db.execute(select(Org).where(Org.org_name == organization))
    org = result.scalar_one_or_none()
    if org is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                            detail="Organization not found")
    if current_user not in org.user_ids:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail="Not a member of this organization")
    return org.user_ids


@orgs_router.get("/{organization}/runs", response_model=list[RunSummary])
async def list_org_runs(
    organization: str,
    db: AsyncSession = Depends(get_db),
    current_user: str = Depends(require_user),
):
    member_ids = await _check_membership(organization, current_user, db)
    result = await db.execute(select(Run).where(Run.user_id.in_(member_ids)))
    runs = result.scalars().all()
    return [
        RunSummary(
            id=r.id,
            model=r.config.get("model") if r.config else None,
            concurrency=r.config.get("concurrency") if r.config else None,
            started_at=r.started_at,
            finished_at=r.finished_at,
        )
        for r in runs
    ]


@orgs_router.get("/{organization}/submissions", response_model=list[SubmissionOut])
async def list_org_submissions(
    organization: str,
    db: AsyncSession = Depends(get_db),
    current_user: str = Depends(require_user),
):
    member_ids = await _check_membership(organization, current_user, db)
    result = await db.execute(
        select(Submission).where(Submission.user_id.in_(member_ids))
    )
    return result.scalars().all()
