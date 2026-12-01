from collections.abc import Iterable, Mapping

from sqlalchemy import ColumnElement, delete, exists, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Recording, recording_cameras

CHUNK = 500


def in_cameras(camera_ids: Iterable[int]) -> ColumnElement[bool]:
    """Recordings claimed by any of the cameras, including those where the camera is not the primary one."""
    return Recording.id.in_(
        select(recording_cameras.c.recording_id).where(recording_cameras.c.camera_id.in_(list(camera_ids)))
    )


def unassigned() -> ColumnElement[bool]:
    return ~exists().where(recording_cameras.c.recording_id == Recording.id)


async def replace_memberships(session: AsyncSession, memberships: Mapping[int, Iterable[int]]) -> None:
    """Replaces the camera set of every given recording; does not commit."""
    recording_ids = list(memberships)
    for offset in range(0, len(recording_ids), CHUNK):
        chunk = recording_ids[offset : offset + CHUNK]
        await session.execute(delete(recording_cameras).where(recording_cameras.c.recording_id.in_(chunk)))
    rows = [
        {"recording_id": recording_id, "camera_id": camera_id}
        for recording_id, camera_ids in memberships.items()
        for camera_id in dict.fromkeys(camera_ids)
    ]
    for offset in range(0, len(rows), CHUNK):
        await session.execute(insert(recording_cameras), rows[offset : offset + CHUNK])
