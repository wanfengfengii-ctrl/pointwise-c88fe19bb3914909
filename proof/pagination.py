from dataclasses import dataclass

from rehearsal_api import integer
from score.actions import ActionOccurrence


@dataclass(frozen=True)
class ProofPage:
    number: int
    occurrences: list[ActionOccurrence]


def paginate_occurrences(occurrences, page_size):
    integer(page_size, 'page_size', 1)
    return [ProofPage(number, occurrences[start:start + page_size])
            for number, start in enumerate(range(0, len(occurrences), page_size), 1)]


def fill_route_pages(mapping, draft):
    result = []
    for page in mapping:
        cues = []
        for slot, item in enumerate(page.occurrences, 1):
            cues.append({
                'slot': slot,
                'occurrence_id': item.occurrence_id,
                'name': item.name,
                'beat': item.beat,
                'text': draft.cues.get(item.occurrence_id),
            })
        result.append({'page': page.number, 'cues': cues})
    return result
