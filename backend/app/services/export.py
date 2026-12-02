import asyncio
import logging
import os
import re
import tempfile
from collections.abc import AsyncIterator, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from app.models import Recording
from app.schemas.settings import FFmpegSettings

log = logging.getLogger(__name__)

CHUNK_SIZE = 256 * 1024
SPEED_OUTPUT_FPS = 25

MultiLayout = Literal["auto", "row", "column", "focus"]
MULTI_WIDTH = 1920
MULTI_HEIGHT = 1080
MULTI_GAP = 4
MULTI_FPS = 25
# Clip timestamps often come from file names with one-second precision, so tiny drifts and gaps are ignored.
OFFSET_TOLERANCE = 0.25
MIN_GAP_SECONDS = 2.0
FFMPEG_VERSION = re.compile(r"ffmpeg version n?(\d+)\.")


def write_concat_list(recordings: Iterable[Recording], start: float, end: float, directory: Path) -> Path:
    """Writes an ffconcat file that trims the first and last clip to the requested range."""
    directory.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix="export-", suffix=".ffconcat", dir=directory)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write("ffconcat version 1.0\n")
        for recording in recordings:
            handle.write(f"file {_quote(recording.path)}\n")
            if recording.start_ts < start:
                handle.write(f"inpoint {start - recording.start_ts:.3f}\n")
            if recording.end_ts > end:
                handle.write(f"outpoint {end - recording.start_ts:.3f}\n")
    return Path(name)


def _quote(path: str) -> str:
    return "'" + path.replace("'", "'\\''") + "'"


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


async def _stream_process(args: list[str], cleanup: Sequence[Path]) -> AsyncIterator[bytes]:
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
        for path in cleanup:
            path.unlink(missing_ok=True)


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
    async for chunk in _stream_process(args, [concat_list]):
        yield chunk


# --- Multi-view export -------------------------------------------------------------------------


@dataclass(slots=True)
class Rect:
    x: int
    y: int
    w: int
    h: int


@dataclass(slots=True)
class Segment:
    path: str
    inpoint: float
    outpoint: float
    start: float
    """Real start of the segment, in seconds from the beginning of the export."""

    @property
    def length(self) -> float:
        return self.outpoint - self.inpoint


def _split(total: int, weights: Sequence[float], gap: int) -> list[tuple[int, int]]:
    """Mirrors a CSS grid track list: returns (offset, size) per track."""
    available = total - gap * (len(weights) - 1)
    unit = available / sum(weights)
    tracks, offset = [], 0.0
    for weight in weights:
        begin, end = round(offset / 2) * 2, round((offset + unit * weight) / 2) * 2
        tracks.append((begin, max(2, end - begin)))
        offset += unit * weight + gap
    return tracks


def multi_layout(count: int, layout: MultiLayout) -> list[Rect]:
    """Tile rectangles on the output canvas, laid out like the Multi-view grid in the browser."""
    if count <= 1:
        return [Rect(0, 0, MULTI_WIDTH, MULTI_HEIGHT)]
    if layout == "focus":
        (big_x, big_w), (small_x, small_w) = _split(MULTI_WIDTH, [3, 1], MULTI_GAP)
        rows = _split(MULTI_HEIGHT, [1] * (count - 1), MULTI_GAP)
        return [Rect(big_x, 0, big_w, MULTI_HEIGHT), *(Rect(small_x, y, small_w, h) for y, h in rows)]
    if layout == "row":
        columns, row_count = count, 1
    elif layout == "column":
        columns, row_count = 1, count
    else:
        columns = 1
        while columns * columns < count:
            columns += 1
        row_count = -(-count // columns)
    xs = _split(MULTI_WIDTH, [1] * columns, MULTI_GAP)
    ys = _split(MULTI_HEIGHT, [1] * row_count, MULTI_GAP)
    return [Rect(xs[i % columns][0], ys[i // columns][0], xs[i % columns][1], ys[i // columns][1]) for i in range(count)]


def build_segments(recordings: Sequence[Recording], start: float, end: float) -> list[Segment]:
    """Trims one camera's recordings to the range and removes overlaps between them."""
    segments: list[Segment] = []
    covered = start
    for recording in sorted(recordings, key=lambda item: item.start_ts):
        begin = max(recording.start_ts, covered)
        finish = min(recording.end_ts, end)
        if finish - begin < 0.05:
            continue
        segments.append(
            Segment(recording.path, begin - recording.start_ts, finish - recording.start_ts, begin - start)
        )
        covered = finish
    return segments


def _timestamp_expression(segments: Sequence[Segment]) -> str:
    """setpts offsets that move each concatenated segment back to its real position on the timeline."""
    terms: list[str] = []
    applied: float | None = None
    position = 0.0
    for segment in segments:
        offset = segment.start - position
        if applied is None:
            terms.append(f"{offset:.3f}")
            applied = offset
        elif abs(offset - applied) > OFFSET_TOLERANCE:
            terms.append(f"{offset - applied:+.3f}*gte(T,{position - 0.02:.3f})")
            applied = offset
        position += segment.length
    return "".join(terms)


def _gaps(segments: Sequence[Segment]) -> list[tuple[float, float]]:
    gaps = []
    for previous, current in zip(segments, segments[1:]):
        gap_start = previous.start + previous.length
        if current.start - gap_start > MIN_GAP_SECONDS:
            gaps.append((gap_start, current.start))
    return gaps


def _write_concat(segments: Sequence[Segment], directory: Path) -> Path:
    fd, name = tempfile.mkstemp(prefix="multi-", suffix=".ffconcat", dir=directory)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write("ffconcat version 1.0\n")
        for segment in segments:
            handle.write(f"file {_quote(segment.path)}\n")
            if segment.inpoint > 0.001:
                handle.write(f"inpoint {segment.inpoint:.3f}\n")
            handle.write(f"outpoint {segment.outpoint:.3f}\n")
    return Path(name)


def build_multi_graph(
    tiles: Sequence[list[Segment]], rects: Sequence[Rect], duration: float, speed: int
) -> tuple[str, list[int]]:
    """Returns the filtergraph and, per ffmpeg input, the index of the tile it feeds.

    Every camera is placed on a black canvas at its real time; times without a recording stay black.
    """
    lines = [f"color=c=black:s={MULTI_WIDTH}x{MULTI_HEIGHT}:r={MULTI_FPS}:d={duration / speed:.3f}[base]"]
    inputs: list[int] = []
    last = "base"
    blackouts: list[str] = []
    for index, (segments, rect) in enumerate(zip(tiles, rects)):
        if not segments:
            continue
        input_index = len(inputs)
        inputs.append(index)
        decimate = f"select='not(mod(n,{speed}))'," if speed > 1 else ""
        lines.append(
            f"[{input_index}:v:0]{decimate}"
            f"setpts='(PTS+({_timestamp_expression(segments)})/TB)/{speed}',"
            f"scale={rect.w}:{rect.h}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
            f"pad={rect.w}:{rect.h}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1[cam{index}]"
        )
        lines.append(f"[{last}][cam{index}]overlay={rect.x}:{rect.y}:eof_action=pass[mix{index}]")
        last = f"mix{index}"
        gaps = _gaps(segments)
        if gaps:
            enable = "+".join(f"between(t,{begin / speed:.3f},{end / speed:.3f})" for begin, end in gaps)
            blackouts.append(
                f"drawbox=x={rect.x}:y={rect.y}:w={rect.w}:h={rect.h}:color=black:t=fill:enable='{enable}'"
            )
    lines.append(f"[{last}]{','.join([*blackouts, 'format=yuv420p'])}[out]")
    return ";\n".join(lines), inputs


_graph_flag_cache: dict[str, str] = {}


async def _graph_script_flag(ffmpeg_path: str) -> str:
    """FFmpeg 7 replaced -filter_complex_script with the -/filter_complex file syntax."""
    if ffmpeg_path not in _graph_flag_cache:
        from app.services.ffmpeg import version

        line = await version(ffmpeg_path) or ""
        match = FFMPEG_VERSION.search(line)
        legacy = match is not None and int(match.group(1)) < 7
        _graph_flag_cache[ffmpeg_path] = "-filter_complex_script" if legacy else "-/filter_complex"
    return _graph_flag_cache[ffmpeg_path]


async def stream_multi_export(
    ff: FFmpegSettings,
    tiles: Sequence[list[Segment]],
    layout: MultiLayout,
    duration: float,
    speed: int,
    directory: Path,
) -> AsyncIterator[bytes]:
    """Renders several cameras into one MP4 laid out like the Multi-view, streamed as it encodes."""
    directory.mkdir(parents=True, exist_ok=True)
    graph, inputs = build_multi_graph(tiles, multi_layout(len(tiles), layout), duration, speed)
    cleanup: list[Path] = []
    try:
        input_args: list[str] = []
        for tile_index in inputs:
            concat = _write_concat(tiles[tile_index], directory)
            cleanup.append(concat)
            input_args += ["-f", "concat", "-safe", "0", "-i", str(concat)]
        fd, script = tempfile.mkstemp(prefix="multi-", suffix=".graph", dir=directory)
        cleanup.append(Path(script))
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(graph)
        flag = await _graph_script_flag(ff.ffmpeg_path)
    except BaseException:
        for path in cleanup:
            path.unlink(missing_ok=True)
        raise

    args = [
        ff.ffmpeg_path, "-hide_banner", "-loglevel", "error", "-nostdin",
        *input_args,
        flag, script,
        "-map", "[out]", "-an",
        "-t", f"{duration / speed:.3f}",
        "-c:v", "libx264", "-preset", ff.video_preset, "-crf", str(ff.video_quality), "-pix_fmt", "yuv420p",
        "-movflags", "frag_keyframe+empty_moov+default_base_moof",
        "-f", "mp4", "pipe:1",
    ]
    async for chunk in _stream_process(args, cleanup):
        yield chunk
