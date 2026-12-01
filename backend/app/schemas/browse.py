from typing import Literal

from pydantic import BaseModel

from app.models import ThumbStatus

BrowseSort = Literal["newest", "oldest", "name", "size"]


class BrowseFolder(BaseModel):
    name: str
    path: str
    files: int
    size: int
    latest: float | None


class BrowseFile(BaseModel):
    id: int
    name: str
    camera_id: int | None
    start_ts: float
    end_ts: float
    duration: float
    size: int
    container: str
    video_codec: str | None
    thumb_status: ThumbStatus


class BrowseResult(BaseModel):
    roots: list[str]
    root: str
    path: str
    folders: list[BrowseFolder]
    files: list[BrowseFile]
    total_files: int
    offset: int
    limit: int
