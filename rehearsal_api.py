import argparse
import json
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from sqlite3 import DatabaseError
from urllib.parse import unquote, urlsplit


ROUTES = ('left', 'right')
MAX_DB_INT = (1 << 63) - 1


class BusinessError(Exception):
    def __init__(self, code, message, status=400):
        super().__init__(message)
        self.code = code
        self.status = status


class StatusResponse(Exception):
    """A successful business result delivered with a non-200 HTTP status."""

    def __init__(self, status, payload):
        super().__init__('status response')
        self.status = status
        self.payload = payload


def fields(value, required=(), optional=()):
    if not isinstance(value, dict):
        raise BusinessError('invalid_input', 'Expected a JSON object.')
    missing = set(required) - value.keys()
    unknown = value.keys() - set(required) - set(optional)
    if missing or unknown:
        raise BusinessError('invalid_input', f'Invalid fields. Missing: {sorted(missing)}. Unknown: {sorted(unknown)}.')
    return value


def text(value, name):
    if not isinstance(value, str) or not value.strip():
        raise BusinessError('invalid_input', f'{name} must be nonblank text.')
    try:
        value.encode('utf-8')
    except UnicodeEncodeError as exc:
        raise BusinessError('invalid_input', f'{name} must be valid Unicode.') from exc
    return value


def integer(value, name, minimum=None, maximum=None):
    if type(value) is not int:
        raise BusinessError('invalid_input', f'{name} must be an integer.')
    if minimum is not None and value < minimum:
        raise BusinessError('invalid_input', f'{name} must be at least {minimum}.')
    if maximum is not None and value > maximum:
        raise BusinessError('invalid_input', f'{name} must be at most {maximum}.')
    return value


def record_id(value, name):
    return integer(value, name, 1, MAX_DB_INT)


def path_id(value, name):
    if not value.isascii() or not value.isdecimal() or len(value) > 19:
        raise BusinessError('invalid_input', f'{name} must be a positive integer.')
    return record_id(int(value), name)


def route_name(value):
    if value not in ROUTES:
        raise BusinessError('invalid_input', 'Route must be left or right.')
    return value


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


def _unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'Duplicate JSON key: {key}')
        result[key] = value
    return result


def _reject_constant(value):
    raise ValueError(f'Invalid JSON number: {value}')


def _request_json(handler):
    try:
        length = int(handler.headers.get('Content-Length', ''))
        if length < 1:
            raise ValueError('Missing request body')
        raw = handler.rfile.read(length)
        if len(raw) != length:
            raise ValueError('Incomplete request body')
        return json.loads(raw.decode('utf-8'), object_pairs_hook=_unique_keys, parse_constant=_reject_constant)
    except (ValueError, OverflowError, RecursionError) as exc:
        raise BusinessError('invalid_json', 'Expected a complete UTF-8 JSON body.') from exc


def make_json_handler(connect, dispatch):
    class JsonHandler(BaseHTTPRequestHandler):
        def setup(self):
            self.request.settimeout(10)
            super().setup()

        def log_message(self, format, *args):
            pass

        def do_GET(self):
            self._serve('GET')

        def do_POST(self):
            self._serve('POST')

        def _serve(self, method):
            status = 200
            try:
                target = urlsplit(self.path).path
                parts = tuple(unquote(part) for part in target.removeprefix('/').split('/'))
                body = _request_json(self) if method == 'POST' else None
                with closing(connect()) as db:
                    result = dispatch(db, method, parts, body)
            except BusinessError as exc:
                status = exc.status
                result = {'error': exc.code, 'message': str(exc)}
            except StatusResponse as exc:
                status = exc.status
                result = exc.payload
            except DatabaseError:
                status = 500
                result = {'error': 'storage_error', 'message': 'The local database operation failed.'}
            except TimeoutError:
                status = 408
                result = {'error': 'request_timeout', 'message': 'The request body did not arrive in time.'}
            encoded = canonical(result).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

    return JsonHandler


def serve_cli(factory, description, port, argv=None):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument('--db', required=True)
    parser.add_argument('--port', type=int, default=port)
    args = parser.parse_args(argv)
    with ThreadingHTTPServer(('127.0.0.1', args.port), factory(args.db)) as server:
        print(f'Listening on 127.0.0.1:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return
