from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require_user
from app.database import get_db
from app.models import Run, Submission, Submitter
from app.schemas import RunSummary, SubmissionOut

router = APIRouter(prefix="/orgs", tags=["orgs"])


async def _get_org_and_check_membership(
    org_id: UUID, current_user: str, db: AsyncSession
) -> Submitter:
    org = await db.get(Submitter, org_id)
    if not org:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found")
    member_ids = [str(uid) for uid in org.user_id]
    if current_user not in member_ids:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not a member of this organization")
    return org


@router.get("/{org_id}/runs", response_model=list[RunSummary])
async def list_org_runs(
    org_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: str = Depends(require_user),
):
    org = await _get_org_and_check_membership(org_id, current_user, db)
    member_ids = [str(uid) for uid in org.user_id]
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


@router.get("/{org_id}/submissions", response_model=list[SubmissionOut])
async def list_org_submissions(
    org_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: str = Depends(require_user),
):
    org = await _get_org_and_check_membership(org_id, current_user, db)
    member_ids = [str(uid) for uid in org.user_id]
    result = await db.execute(select(Submission).where(Submission.user_id.in_(member_ids)))
    return result.scalars().all()
