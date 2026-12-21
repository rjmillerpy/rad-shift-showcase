"""Moderators review coordination clusters: /integrity."""

import time

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.admin.models import AdminAction
from app.auth.models import User
from app.common.db import get_db
from app.common.deps import require_admin, verified_user
from app.common.schema import FrozenModel

from .models import CLEARED, CONFIRMED, OPEN, CoordinationCluster

integrity_router = APIRouter()


class ClusterOut(FrozenModel):
    id: int
    detected_at: int
    status: str
    members: list[str]
    shared_posts: int


class ClusterList(FrozenModel):
    clusters: list[ClusterOut]


def _admin(user: User = Depends(verified_user)) -> User:
    require_admin(user)
    return user


def _out(cluster: CoordinationCluster, db: Session) -> ClusterOut:
    names: dict[int, str] = dict(
        db.query(User.id, User.username).filter(User.id.in_(cluster.members)).all()
    )
    return ClusterOut(
        id=cluster.id,
        detected_at=cluster.detected_at,
        status=cluster.status,
        members=[str(names.get(uid, f"#{uid}")) for uid in cluster.members],
        shared_posts=cluster.shared_posts,
    )


@integrity_router.get("/clusters")
def clusters(
    status: str = OPEN, admin: User = Depends(_admin), db: Session = Depends(get_db)
) -> ClusterList:
    rows = (
        db.query(CoordinationCluster)
        .filter_by(status=status)
        .order_by(CoordinationCluster.detected_at.desc())
        .limit(100)
    )
    return ClusterList(clusters=[_out(c, db) for c in rows])


def _decide(cluster_id: int, status: str, admin: User, db: Session) -> ClusterOut:
    cluster = db.get(CoordinationCluster, cluster_id)
    if cluster is None:
        raise HTTPException(status_code=404, detail="No such cluster")
    if cluster.status != OPEN:
        raise HTTPException(status_code=400, detail="A moderator already decided this one")
    cluster.status, cluster.reviewed_by, cluster.reviewed_at = status, admin.id, int(time.time())
    # In the chained moderation log (app/admin/chain.py), like every decision.
    db.add(
        AdminAction(
            admin_user_id=admin.id,
            action_type=f"{status}_coordination",
            target_type="coordination_cluster",
            target_id=cluster.id,
            reason=None,
            action_metadata={"members": cluster.members},
            unix_timestamp=int(time.time()),
        )
    )
    db.commit()
    return _out(cluster, db)


@integrity_router.post("/clusters/{cluster_id}/clear")
def clear(
    cluster_id: int, admin: User = Depends(_admin), db: Session = Depends(get_db)
) -> ClusterOut:
    """Ordinary people after all: their reactions count again."""
    return _decide(cluster_id, CLEARED, admin, db)


@integrity_router.post("/clusters/{cluster_id}/confirm")
def confirm(
    cluster_id: int, admin: User = Depends(_admin), db: Session = Depends(get_db)
) -> ClusterOut:
    """Coordinated: their reactions stay damped. Accounts are dealt with under the site rules."""
    return _decide(cluster_id, CONFIRMED, admin, db)
