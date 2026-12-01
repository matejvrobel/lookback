import asyncio
import logging
import os
import tempfile
from collections.abc import AsyncIterator, Iterable
from pathlib import Path

from app.models import Recording
from app.schemas.settings import FFmpegSettings

log = logging.getLogger(__name__)

CHUNK_SIZE = 256 * 1024
SPEED_OUTPUT_FPS = 25


def write_concat_list(recordings: Iterable[Recording], start: float, end: float, directory: Path) -> Path:
    """Writes an ffconcat file that trims the first and last clip to the requested range."""
    directory.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix="export-", suffix=".ffconcat", dir=directory)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write("ffconcat version 1.0\n")
        for recording in recordings:
            quoted = recording.path.replace("'", "'\\''")
            handle.write(f"file '{quoted}'\n")
            if recording.start_ts < start:
                handle.write(f"inpoint {start - recording.start_ts:.3f}\n")
            if recording.end_ts > end:
                handle.write(f"outpoint {end - recording.start_ts:.3f}\n")
    return Path(name)


def _output_args(ff: FFmpegSettings, video_codec: str | None, speed: int) -> list[str]:
    if speed == 1:
        return [
            "-map", "0:v:0", "-map", "0:a:0?", "-c", "copy",
            *(["-tag:v", "hvc1"] if video_codec == "hevc" else []),
            "-avoid_negative_ts", "make_zero",
        ]
    return [
        "-map", "0:v:0", "-an",
        "-vf", f"setpts=PTS/{speed},fps={SPEED_OUTPUT_FPS}",
        "-c:v", "libx264", "-preset", ff.video_preset, "-crf", str(ff.video_quality), "-pix_fmt", "yuv420p",
    ]


async def stream_export(
    ff: FFmpegSettings, concat_list: Path, video_codec: str | None, speed: int = 1
) -> AsyncIterator[bytes]:
    """Joins the listed clips into one fragmented MP4 so the download starts immediately.

    Speed 1 stream-copies; faster speeds re-encode the video without audio.
    """
    args = [
        ff.ffmpeg_path, "-hide_banner", "-loglevel", "error", "-nostdin",
        "-f", "concat", "-safe", "0", "-i", str(concat_list),
        *_output_args(ff, video_codec, speed),
        "-movflags", "frag_keyframe+empty_moov+default_base_moof",
        "-f", "mp4", "pipe:1",
    ]
    process = await asyncio.create_subprocess_exec(
        *args,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stderr_task = asyncio.create_task(process.stderr.read())
    try:
        while chunk := await process.stdout.read(CHUNK_SIZE):
            yield chunk
        await process.wait()
        if process.returncode:
            stderr = (await stderr_task).decode(errors="replace")
            log.warning("Export ended with code %s: %s", process.returncode, stderr[:500])
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
        stderr_task.cancel()
        concat_list.unlink(missing_ok=True)
