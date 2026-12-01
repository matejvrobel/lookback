from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, select

from app.api.deps import SessionDep
from app.models import Recording
from app.schemas.browse import BrowseFile, BrowseFolder, BrowseResult, BrowseSort
from app.services.scanner import normalize_root
from app.services.settings_store import settings_store

router = APIRouter(prefix="/browse", tags=["browse"])

SORT_ORDER = {
    "newest": (Recording.start_ts.desc(), Recording.id.desc()),
    "oldest": (Recording.start_ts.asc(), Recording.id.asc()),
    "name": (Recording.rel_path.asc(),),
    "size": (Recording.size.desc(), Recording.id.desc()),
}


def _like_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


async def _roots(session: SessionDep) -> list[str]:
    configured = [normalize_root(root) for root in settings_store.current.library.root_folders]
    indexed = list(await session.scalars(select(Recording.root).distinct().order_by(Recording.root)))
    return configured + [root for root in indexed if root not in configured]


@router.get("", response_model=BrowseResult)
async def browse(
    session: SessionDep,
    root: str | None = Query(None, description="Root folder; defaults to the first configured one"),
    path: str = Query("", description="Folder relative to the root, with forward slashes"),
    q: str | None = Query(None, description="Filter files in this folder by name"),
    sort: BrowseSort = "newest",
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
) -> BrowseResult:
    """Lists the sub-folders and recordings of one folder, built from the index rather than the disk."""
    roots = await _roots(session)
    if not roots:
        return BrowseResult(roots=[], root="", path="", folders=[], files=[], total_files=0, offset=offset, limit=limit)
    root = normalize_root(root) if root else roots[0]
    if root not in roots:
        raise HTTPException(404, "Unknown root folder")

    path = path.replace("\\", "/").strip("/")
    if path and any(part in ("", ".", "..") for part in path.split("/")):
        raise HTTPException(422, "Invalid folder path")
    prefix = f"{path}/" if path else ""
    rest = func.substr(Recording.rel_path, len(prefix) + 1)
    slash = func.instr(rest, "/")
    in_folder = (Recording.root == root, Recording.rel_path.like(f"{_like_escape(prefix)}%", escape="\\"))

    child = func.substr(rest, 1, slash - 1)
    folder_rows = await session.execute(
        select(child, func.count(), func.sum(Recording.size), func.max(Recording.start_ts))
        .where(*in_folder, slash > 0)
        .group_by(child)
        .order_by(child)
    )
    folders = [
        BrowseFolder(name=name, path=f"{prefix}{name}", files=count, size=size or 0, latest=latest)
        for name, count, size, latest in folder_rows
    ]

    file_filter = [*in_folder, slash == 0]
    if q and q.strip():
        file_filter.append(rest.like(f"%{_like_escape(q.strip())}%", escape="\\"))
    total = await session.scalar(select(func.count()).select_from(Recording).where(*file_filter)) or 0
    rows = await session.scalars(
        select(Recording).where(*file_filter).order_by(*SORT_ORDER[sort]).offset(offset).limit(limit)
    )
    files = [
        BrowseFile(
            id=recording.id,
            name=recording.rel_path[len(prefix):],
            camera_id=recording.camera_id,
            start_ts=recording.start_ts,
            end_ts=recording.end_ts,
            duration=recording.duration,
            size=recording.size,
            container=recording.container,
            video_codec=recording.video_codec,
            thumb_status=recording.thumb_status,
        )
        for recording in rows
    ]

    return BrowseResult(
        roots=roots, root=root, path=path, folders=folders, files=files, total_files=total, offset=offset, limit=limit
    )
