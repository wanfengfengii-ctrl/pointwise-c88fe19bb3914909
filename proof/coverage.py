from dataclasses import dataclass

from rehearsal_api import ROUTES


@dataclass(frozen=True)
class CoverageResult:
    missing: list[dict[str, str]]
    approvable: bool


def check_coverage(occurrences, drafts):
    missing = []
    for route in ROUTES:
        cues = drafts[route].cues
        for item in occurrences:
            cue = cues.get(item.occurrence_id)
            if not cue or not cue.strip():
                missing.append({'route': route, 'occurrence_id': item.occurrence_id})
    return CoverageResult(missing, bool(occurrences) and not missing)
