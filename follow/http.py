from contextlib import closing
from functools import partial

from follow.intake import intake, list_received_issues, read_received_issue
from follow.pages import claim_page
from follow.sessions import open_session
from follow.store import ensure_follow_schema, open_follow_database
from rehearsal_api import BusinessError, fields, make_json_handler, path_id, serve_cli
from review.close import close_session
from review.history import ensure_closure_schema, read_closure


def _dispatch(db, method, parts, body):
    match method, parts:
        case 'POST', ('intake',):
            fields(body, ('scene', 'payload'))
            return intake(db, **body)
        case 'GET', ('receipts', scene, curtain):
            return {'receipts': [record.source() for record in list_received_issues(db, scene, curtain)]}
        case 'GET', ('receipts', number):
            record = read_received_issue(db, path_id(number, 'receipt_id'))
            return {**record.source(), 'payload': record.payload}
        case 'POST', ('open',):
            fields(body, ('scene', 'curtain', 'session_id'))
            return open_session(db, **body)
        case 'POST', ('page',):
            fields(body, ('session_id', 'page'))
            return claim_page(db, **body)
        case 'POST', ('close',):
            fields(body, ('session_id', 'request_id'))
            return close_session(db, **body)
        case 'GET', ('closures', number):
            return read_closure(db, path_id(number, 'closure_id'))
    raise BusinessError('unknown_endpoint', 'The follow endpoint was not found.', 404)


def make_follow_handler(database):
    connect = partial(open_follow_database, database)
    with closing(connect()) as db:
        ensure_follow_schema(db)
        ensure_closure_schema(db)
    return make_json_handler(connect, _dispatch)


def main(argv=None):
    serve_cli(make_follow_handler, 'Run the offline follow desk.', 8762, argv)


if __name__ == '__main__':
    main()
