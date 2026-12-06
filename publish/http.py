from contextlib import closing
from dataclasses import asdict
from functools import partial

from proof.approval import approve_proof, ensure_approval_schema
from proof.preview import ensure_preview_schema, preview, read_preview
from publish.class_passes import create_class_pass, ensure_class_pass_schema, read_class_pass
from publish.delivery import deliver_issue
from publish.history import ensure_issue_schema, read_issue_record
from publish.issues import issue
from rehearsal_api import BusinessError, fields, make_json_handler, path_id, serve_cli
from score.actions import read_action_score
from score.revisions import read_revision, revise
from score.routes import read_route_draft
from score.scenes import list_curtains
from score.store import ensure_score_schema, open_hall_database


def _dispatch(db, method, parts, body):
    match method, parts:
        case 'POST', ('revise',):
            return revise(db, body)
        case 'POST', ('class-passes',):
            return create_class_pass(db, body)
        case 'GET', ('class-passes', number):
            return read_class_pass(db, path_id(number, 'class_pass_id'))
        case 'POST', ('preview',):
            fields(body, ('scene', 'curtain', 'left_draft', 'right_draft', 'page_size'))
            return asdict(preview(db, **body))
        case 'POST', ('approve',):
            fields(body, ('proof_id',))
            approved = approve_proof(db, **body)
            return {'proof_id': approved.proof_id, 'status': 'approved'}
        case 'POST', ('issue',):
            fields(body, ('proof_id', 'route', 'request_id'))
            return issue(db, **body)
        case 'GET', ('scenes', scene, 'curtains'):
            return {'curtains': list_curtains(db, scene)}
        case 'GET', ('revisions', number):
            return read_revision(db, path_id(number, 'revision_id'))
        case 'GET', ('scores', number):
            return asdict(read_action_score(db, path_id(number, 'score_id')))
        case 'GET', ('drafts', number):
            return asdict(read_route_draft(db, path_id(number, 'draft_id')))
        case 'GET', ('proofs', number):
            return asdict(read_preview(db, path_id(number, 'proof_id')))
        case 'GET', ('issues', route, number):
            return deliver_issue(read_issue_record(db, route, path_id(number, 'issue_no')))
    raise BusinessError('unknown_endpoint', 'The hall endpoint was not found.', 404)


def make_hall_handler(database):
    connect = partial(open_hall_database, database)
    with closing(connect()) as db:
        ensure_score_schema(db)
        ensure_preview_schema(db)
        ensure_approval_schema(db)
        ensure_issue_schema(db)
        ensure_class_pass_schema(db)
    return make_json_handler(connect, _dispatch)


def main(argv=None):
    serve_cli(make_hall_handler, 'Run the rehearsal hall service.', 8761, argv)


if __name__ == '__main__':
    main()
