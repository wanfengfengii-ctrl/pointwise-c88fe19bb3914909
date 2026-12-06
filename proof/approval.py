import json
from dataclasses import asdict, dataclass

from proof.preview import ProofPreview, read_preview
from rehearsal_api import BusinessError, canonical, record_id
from score.store import hall_transaction


@dataclass(frozen=True)
class ApprovedProof:
    proof_id: int
    view: ProofPreview


def ensure_approval_schema(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS approved_proofs (
            proof_id INTEGER PRIMARY KEY REFERENCES proof_previews(proof_id),
            snapshot TEXT NOT NULL
        )
    ''')


def approve_proof(db, proof_id):
    with hall_transaction(db):
        view = read_preview(db, proof_id)
        if not view.approvable:
            raise BusinessError('proof_incomplete', 'Approval requires a nonempty score with both routes complete.', 409)
        db.execute('''
            INSERT INTO approved_proofs (proof_id, snapshot) VALUES (?, ?)
            ON CONFLICT(proof_id) DO NOTHING
        ''', (proof_id, canonical(asdict(view))))
        return read_approved_proof(db, proof_id)


def read_approved_proof(db, proof_id):
    record_id(proof_id, 'proof_id')
    row = db.execute('SELECT snapshot FROM approved_proofs WHERE proof_id = ?', (proof_id,)).fetchone()
    if row is None:
        read_preview(db, proof_id)
        raise BusinessError('proof_not_approved', 'The preview has not been approved.', 409)
    return ApprovedProof(proof_id, ProofPreview(**json.loads(row['snapshot'])))
