import logging
import re
from collections.abc import Iterable
from dataclasses import dataclass

from app.models import Camera, MatchType

log = logging.getLogger(__name__)

ROOT_FOLDER_VALUES = frozenset({"", "."})


@dataclass(frozen=True, slots=True)
class MatchRule:
    camera_id: int
    match_type: MatchType
    value: str
    pattern: re.Pattern[str] | None
    timestamp_pattern: re.Pattern[str] | None


class CameraMatcher:
    """Assigns a relative recording path to the first matching camera, ordered by priority."""

    def __init__(self, cameras: Iterable[Camera]) -> None:
        ordered = sorted((c for c in cameras if c.enabled), key=lambda c: (c.priority, c.id))
        self.rules = [rule for rule in map(self._compile, ordered) if rule is not None]

    @staticmethod
    def _compile(camera: Camera) -> MatchRule | None:
        try:
            pattern = re.compile(camera.match_value, re.IGNORECASE) if camera.match_type == MatchType.regex else None
            timestamp_pattern = re.compile(camera.timestamp_regex) if camera.timestamp_regex else None
        except re.error as exc:
            log.warning("Camera %r has an invalid regex and is ignored: %s", camera.name, exc)
            return None
        value = camera.match_value.strip().replace("\\", "/").strip("/").lower()
        return MatchRule(camera.id, camera.match_type, value, pattern, timestamp_pattern)

    def match(self, rel_path: str) -> MatchRule | None:
        matches = self.match_all(rel_path, first_only=True)
        return matches[0] if matches else None

    def match_all(self, rel_path: str, first_only: bool = False) -> list[MatchRule]:
        """Every camera rule that claims the path, in priority order."""
        posix = rel_path.replace("\\", "/")
        lowered = posix.lower()
        folders, _, filename = lowered.rpartition("/")
        folder_parts = folders.split("/") if folders else []

        matches: list[MatchRule] = []
        for rule in self.rules:
            if rule.match_type == MatchType.folder:
                if rule.value in ROOT_FOLDER_VALUES:
                    hit = not folder_parts
                elif "/" in rule.value:
                    hit = lowered.startswith(rule.value + "/")
                else:
                    hit = rule.value in folder_parts
            elif rule.match_type == MatchType.prefix:
                hit = filename.startswith(rule.value)
            else:
                hit = rule.pattern is not None and rule.pattern.search(posix) is not None
            if hit:
                matches.append(rule)
                if first_only:
                    break
        return matches
