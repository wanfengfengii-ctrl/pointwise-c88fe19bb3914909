from dataclasses import dataclass

from follow.intake import ReceivedIssue, list_received_issues


@dataclass(frozen=True)
class ReceivedPair:
    left: ReceivedIssue
    right: ReceivedIssue


def choose_same_proof_pair(db, scene, curtain):
    by_route = {'left': {}, 'right': {}}
    for received in list_received_issues(db, scene, curtain):
        by_route[received.route][received.proof_id] = received
    left = by_route['left']
    right = by_route['right']
    complete_proofs = left.keys() & right.keys()
    if not complete_proofs:
        return None
    proof_id = max(complete_proofs)
    return ReceivedPair(left[proof_id], right[proof_id])
