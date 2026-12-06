import argparse
from contextlib import closing
from functools import partial
from http.server import ThreadingHTTPServer

from follow.class_passes import intake_class_pass, open_limited_session, read_desk_class_pass
from follow.intake import intake, list_received_issues, read_received_issue
from follow.pages import claim_page
from follow.sessions import open_session
from follow.store import ensure_follow_schema, open_follow_database
from rehearsal_api import BusinessError, fields, make_json_handler, path_id
from review.close import close_session
from review.history import ensure_closure_schema, read_closure


CLASS_PASS_MARKER = 'class_pass_id'


def _is_class_pass(payload):
    return isinstance(payload, dict) and CLASS_PASS_MARKER in payload


def make_dispatch(desk_id):
    def _dispatch(db, method, parts, body):
        match method, parts:
            case 'POST', ('intake',):
                fields(body, ('scene', 'payload'))
                if _is_class_pass(body['payload']):
                    return intake_class_pass(db, desk_id, body['scene'], body['payload'])
                return intake(db, **body)
            case 'GET', ('receipts', scene, curtain):
                return {'receipts': [record.source() for record in list_received_issues(db, scene, curtain)]}
            case 'GET', ('receipts', number):
                record = read_received_issue(db, path_id(number, 'receipt_id'))
                return {**record.source(), 'payload': record.payload}
            case 'POST', ('open',):
                if _is_class_pass(body):
                    fields(body, ('scene', 'curtain', 'session_id', 'class_pass_id', 'learner_id'))
                    return open_limited_session(db, desk_id, body)
                fields(body, ('scene', 'curtain', 'session_id'))
                return open_session(db, body['scene'], body['curtain'], body['session_id'])
            case 'GET', ('class-passes', number):
                return read_desk_class_pass(db, path_id(number, 'class_pass_id'))
            case 'POST', ('page',):
                fields(body, ('session_id', 'page'))
                return claim_page(db, **body)
            case 'POST', ('close',):
                fields(body, ('session_id', 'request_id'))
                return close_session(db, desk_id=desk_id, **body)
            case 'GET', ('closures', number):
                return read_closure(db, path_id(number, 'closure_id'))
        raise BusinessError('unknown_endpoint', 'The follow endpoint was not found.', 404)
    return _dispatch


def make_follow_handler(database, desk_id=None):
    connect = partial(open_follow_database, database)
    with closing(connect()) as db:
        ensure_follow_schema(db)
        ensure_closure_schema(db)
    return make_json_handler(connect, make_dispatch(desk_id))


def main(argv=None):
    parser = argparse.ArgumentParser(description='Run the offline follow desk.')
    parser.add_argument('--db', required=True)
    parser.add_argument('--port', type=int, default=8762)
    parser.add_argument('--desk-id', dest='desk_id', default=None)
    args = parser.parse_args(argv)
    with ThreadingHTTPServer(('127.0.0.1', args.port),
                            make_follow_handler(args.db, args.desk_id)) as server:
        print(f'Listening on 127.0.0.1:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return


if __name__ == '__main__':
    main()
