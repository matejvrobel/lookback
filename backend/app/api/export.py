import datetime as dt
import re
from urllib.parse import quote
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from app.api.deps import SessionDep
from app.config import get_env
from app.models import Camera, Recording
from app.services.export import MultiLayout, build_segments, stream_export, stream_multi_export, write_concat_list
from app.services.membership import in_cameras
from app.services.membership import unassigned as unassigned_clause
from app.services.settings_store import settings_store
from app.services.timestamps import day_bounds

router = APIRouter(prefix="/export", tags=["export"])

MAX_RANGE = dt.timedelta(days=31)
MAX_MULTI_CAMERAS = 16


def _local(value: dt.datetime, tz: ZoneInfo) -> float:
    return (value if value.tzinfo else value.replace(tzinfo=tz)).timestamp()


def _filename(camera_name: str, start: float, end: float, tz: ZoneInfo, speed: int) -> str:
    begin, finish = dt.datetime.fromtimestamp(start, tz), dt.datetime.fromtimestamp(end, tz)
    safe_name = re.sub(r"[^\w-]+", "_", camera_name).strip("_") or "camera"
    finish_format = "%H-%M-%S" if begin.date() == finish.date() else "%Y-%m-%d_%H-%M-%S"
    suffix = f"_{speed}x" if speed > 1 else ""
    return f"{safe_name}_{begin:%Y-%m-%d_%H-%M-%S}_{finish:{finish_format}}{suffix}.mp4"


def _range(day: dt.date | None, start: dt.datetime | None, end: dt.datetime | None, tz: ZoneInfo) -> tuple[float, float]:
    if day is not None:
        range_start, range_end = day_bounds(day, tz)
    elif start is not None and end is not None:
        range_start, range_end = _local(start, tz), _local(end, tz)
    else:
        raise HTTPException(422, "Pass either date, or both start and end")
    if range_end <= range_start:
        raise HTTPException(422, "The end must be after the start")
    if range_end - range_start > MAX_RANGE.total_seconds():
        raise HTTPException(422, f"The range can be at most {MAX_RANGE.days} days")
    return range_start, range_end


@router.get("")
async def export_video(
    session: SessionDep,
    recording_id: int | None = Query(None, description="Export a single recording"),
    camera_id: int | None = None,
    unassigned: bool = False,
    day: dt.date | None = Query(None, alias="date", description="Whole local day"),
    start: dt.datetime | None = Query(None, description="Local start, e.g. 2026-08-26T10:00"),
    end: dt.datetime | None = Query(None, description="Local end, e.g. 2026-08-27T08:30"),
    speed: int = Query(1, ge=1, le=16, description="1 stream-copies, higher values re-encode a sped-up video"),
):
    """Joins the recordings of one camera in a local time range (or one recording) into a single MP4 download."""
    settings = settings_store.current
    tz = ZoneInfo(settings.general.timezone)

    if recording_id is not None:
        recording = await session.get(Recording, recording_id)
        if recording is None:
            raise HTTPException(404, "Recording not found")
        recordings = [recording]
        range_start, range_end = recording.start_ts, recording.end_ts
        camera = await session.get(Camera, recording.camera_id) if recording.camera_id is not None else None
        camera_name = camera.name if camera else "Unassigned"
    else:
        if (camera_id is None) == (not unassigned):
            raise HTTPException(422, "Pass either camera_id or unassigned=true")
        range_start, range_end = _range(day, start, end, tz)

        camera_name = "Unassigned"
        stmt = (
            select(Recording)
            .where(Recording.start_ts < range_end, Recording.end_ts > range_start)
            .order_by(Recording.start_ts)
        )
        if camera_id is not None:
            camera = await session.get(Camera, camera_id)
            if camera is None:
                raise HTTPException(404, "Camera not found")
            camera_name = camera.name
            stmt = stmt.where(in_cameras([camera_id]))
        else:
            stmt = stmt.where(unassigned_clause())
        recordings = (await session.scalars(stmt)).all()
        if not recordings:
            raise HTTPException(404, "No recordings in the selected range")

    concat_list = write_concat_list(recordings, range_start, range_end, get_env().cache_dir / "exports")
    filename = _filename(
        camera_name, max(range_start, recordings[0].start_ts), min(range_end, recordings[-1].end_ts), tz, speed
    )
    return StreamingResponse(
        stream_export(settings.ffmpeg, concat_list, recordings[0].video_codec, speed),
        media_type="video/mp4",
        headers={"Content-Disposition": f"attachment; filename*=utf-8''{quote(filename)}"},
    )


@router.get("/multi")
async def export_multi_view(
    session: SessionDep,
    camera_id: list[int] = Query(..., description="Cameras in tile order; with layout=focus the first one is large"),
    layout: MultiLayout = "auto",
    day: dt.date | None = Query(None, alias="date", description="Whole local day"),
    start: dt.datetime | None = Query(None, description="Local start, e.g. 2026-08-26T10:00"),
    end: dt.datetime | None = Query(None, description="Local end, e.g. 2026-08-27T08:30"),
    speed: int = Query(1, ge=1, le=16, description="Playback speed of the rendered video"),
):
    """Renders several cameras side by side into one MP4, in the same layout as the Multi-view."""
    settings = settings_store.current
    tz = ZoneInfo(settings.general.timezone)
    camera_ids = list(dict.fromkeys(camera_id))
    if not camera_ids or len(camera_ids) > MAX_MULTI_CAMERAS:
        raise HTTPException(422, f"Pass between 1 and {MAX_MULTI_CAMERAS} cameras")
    range_start, range_end = _range(day, start, end, tz)

    recordings_by_camera: list[list[Recording]] = []
    for cid in camera_ids:
        if await session.get(Camera, cid) is None:
            raise HTTPException(404, f"Camera {cid} not found")
        stmt = (
            select(Recording)
            .where(Recording.start_ts < range_end, Recording.end_ts > range_start, in_cameras([cid]))
            .order_by(Recording.start_ts)
        )
        recordings_by_camera.append(list((await session.scalars(stmt)).all()))

    found = [recording for recordings in recordings_by_camera for recording in recordings]
    if not found:
        raise HTTPException(404, "No recordings in the selected range")
    # Start at the first recording and end with the last one, instead of rendering black around them.
    range_start = max(range_start, min(recording.start_ts for recording in found))
    range_end = min(range_end, max(recording.end_ts for recording in found))
    tiles = [build_segments(recordings, range_start, range_end) for recordings in recordings_by_camera]

    filename = _filename(f"Multi-view_{len(camera_ids)}_cameras", range_start, range_end, tz, speed)
    return StreamingResponse(
        stream_multi_export(
            settings.ffmpeg, tiles, layout, range_end - range_start, speed, get_env().cache_dir / "exports"
        ),
        media_type="video/mp4",
        headers={"Content-Disposition": f"attachment; filename*=utf-8''{quote(filename)}"},
    )
