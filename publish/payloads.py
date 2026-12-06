from dataclasses import asdict, dataclass

from proof.approval import ApprovedProof
from rehearsal_api import canonical


@dataclass(frozen=True)
class IssuePayload:
    version: int
    scene: str
    curtain: str
    proof_id: int
    route: str
    draft_id: int
    issue_no: int
    pages: list


def build_issue_payload(approved: ApprovedProof, route, issue_no):
    view = approved.view
    pages = []
    for page in view.pages[route]:
        cues = [{key: cue[key] for key in ('slot', 'name', 'beat', 'text')}
                for cue in page['cues']]
        pages.append({'page': page['page'], 'cues': cues})
    return IssuePayload(
        1, view.scene, view.curtain, approved.proof_id, route,
        view.draft_ids[route], issue_no, pages,
    )


def encode_issue_payload(payload):
    return canonical(asdict(payload))
