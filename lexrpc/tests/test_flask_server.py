"""Unit tests for flask_server.py."""
from collections import defaultdict
from datetime import datetime, timedelta
from threading import Barrier, Condition, Thread
import time
from unittest import skip, TestCase
from unittest.mock import patch

import dag_cbor
from flask import Flask
from multiformats import CID
from simple_websocket import ConnectionClosed

from .. import base
from ..base import XrpcError

from .. import flask_server
from ..flask_server import init_flask, Subscriber, subscription
from ..server import Redirect, Server
from .lexicons import LEXICONS
from .test_base import NOW
from .test_server import server


class FakeConnection:
    """Fake of :class:`simple_websocket.ws.WSConnection`."""
    exc = None
    sent = []
    connected = True
    closed = None

    @classmethod
    def send(cls, msg):
        if cls.exc:
            raise cls.exc
        cls.sent.append(msg)

    @classmethod
    def close(cls, reason=None, message=None):
        cls.closed = (reason, message)


class XrpcEndpointTest(TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        cls.app = Flask(__name__)
        init_flask(server, cls.app)
        base.now = lambda: NOW

    def setUp(self):
        self.client = self.app.test_client()
        FakeConnection.exc = None
        FakeConnection.sent = []
        FakeConnection.connected = True
        FakeConnection.closed = None

        flask_server.subscribers = defaultdict(list)

    def tearDown(self):
        server._methods.pop('io.example.cidBytes', None)
        server._methods.pop('io.example.cidBytesInput', None)
        server._methods.pop('io.example.delayedSubscribe', None)
        server._methods.pop('io.example.valueError', None)
        server._methods.pop('io.example.xrpcError', None)

    def test_procedure(self):
        input = {
            'foo': 'xyz',
            'bar': 3,
        }
        resp = self.client.post('/xrpc/io.example.procedure', json=input)
        self.assertEqual(200, resp.status_code)
        self.assertEqual(input, resp.json)

    def test_query(self):
        resp = self.client.get('/xrpc/io.example.query?x=y')
        self.assertEqual(200, resp.status_code)
        self.assertEqual('application/json', resp.headers['Content-Type'])
        self.assertEqual({'foo': 'y', 'bar': 5}, resp.json)

    def test_query_output_cid_and_bytes(self):
        cid = CID.decode('bafyreiblaotetvwobe7cu2uqvnddr6ew2q3cu75qsoweulzku2egca4dxq')

        @server.method('io.example.cidBytes')
        def cid_bytes(input):
            return {
                'blob': {
                    '$type': 'blob',
                    'ref': cid,
                    'mimeType': 'foo/bar',
                    'size': 2,
                },
                'cid': cid,
                'data': b'hi',
            }

        resp = self.client.get('/xrpc/io.example.cidBytes')
        self.assertEqual(200, resp.status_code, resp.json)
        self.assertEqual('application/json', resp.headers['Content-Type'])
        self.assertEqual({
            'blob': {
                '$type': 'blob',
                'ref': {'$link': cid.encode('base32')},
                'mimeType': 'foo/bar',
                'size': 2,
            },
            'cid': {'$link': cid.encode('base32')},
            'data': {'$bytes': 'aGk'},
        }, resp.json)

    def test_procedure_input_cid_and_bytes(self):
        cid = CID.decode('bafyreiblaotetvwobe7cu2uqvnddr6ew2q3cu75qsoweulzku2egca4dxq')
        got = []

        @server.method('io.example.cidBytesInput')
        def cid_bytes_input(input):
            got.append(input)

        resp = self.client.post('/xrpc/io.example.cidBytesInput', json={
            'blob': {
                '$type': 'blob',
                'ref': {'$link': cid.encode('base32')},
                'mimeType': 'foo/bar',
                'size': 2,
            },
            'cid': {'$link': cid.encode('base32')},
            'data': {'$bytes': 'aGk'},
        })
        self.assertEqual(200, resp.status_code, resp.json)
        self.assertEqual([{
            'blob': {
                '$type': 'blob',
                'ref': cid,
                'mimeType': 'foo/bar',
                'size': 2,
            },
            'cid': cid,
            'data': b'hi',
        }], got)

    def test_options(self):
        resp = self.client.options('/xrpc/io.example.query')
        self.assertEqual(200, resp.status_code)
        self.assertEqual('*', resp.headers['Access-Control-Allow-Origin'])
        self.assertEqual('', resp.get_data(as_text=True))

    def test_no_params_input_output(self):
        resp = self.client.post('/xrpc/io.example.noParamsInputOutput')
        self.assertEqual(200, resp.status_code)

    def test_dashed_name(self):
        resp = self.client.post('/xrpc/io.exa-mple.dashedName')
        self.assertEqual(200, resp.status_code)

    def test_not_nsid(self):
        resp = self.client.post('/xrpc/not_an*nsid')
        self.assertEqual(400, resp.status_code)
        self.assertEqual('application/json', resp.headers['Content-Type'])
        self.assertEqual({
            'error': 'InvalidRequest',
            'message': 'not_an*nsid is not a valid NSID',
        }, resp.json)

    def test_query_boolean_param(self):
        resp = self.client.get('/xrpc/io.example.query?x=&z=false')
        self.assertEqual(200, resp.status_code, resp.json)

        resp = self.client.get('/xrpc/io.example.query?z=foolz')
        self.assertEqual(400, resp.status_code)
        self.assertEqual({
            'error': 'InvalidRequest',
            'message': "Got 'foolz' for boolean parameter z, expected true or false",
        }, resp.json)

    def test_subscription(self):
        handler = subscription(server, 'io.example.subscribe')

        def subscribe():
            with self.app.test_request_context(query_string={'start': 3, 'end': 6}):
                handler(FakeConnection)

        subscriber = Thread(target=subscribe)
        subscriber.start()
        subscriber.join()

        header_bytes = dag_cbor.encode({'hea': 'der'})
        self.assertEqual([
            header_bytes + dag_cbor.encode({'num': 3}),
            header_bytes + dag_cbor.encode({'num': 4}),
            header_bytes + dag_cbor.encode({'num': 5}),
        ], FakeConnection.sent)

    patch.dict(server._methods, {
        'io.example.subscribe': lambda: ({'hea': 'der'}, {'cid': cid}),
    })
    def test_subscription_with_cids(self):
        """Check that we DAG-CBOR encode CID objects ok.

        https://console.cloud.google.com/errors/detail/CNzlgrvr2bHuvwE;service=atproto-hub;time=PT1H;refresh=true;locations=global?project=bridgy-federated
        """
        handler = subscription(server, 'io.example.subscribe')

        cid = CID.decode('bafyreiblaotetvwobe7cu2uqvnddr6ew2q3cu75qsoweulzku2egca4dxq')

        def cid_subscribe():
            yield ({'hea': 'der'}, {'cid': cid})

        def subscribe():
            with self.app.test_request_context(), \
                 patch.dict(server._methods, {'io.example.subscribe': cid_subscribe}):
                handler(FakeConnection)

        subscriber = Thread(target=subscribe)
        subscriber.start()
        subscriber.join()

        self.assertEqual(
            [dag_cbor.encode({'hea': 'der'}) + dag_cbor.encode({'cid': cid})],
            FakeConnection.sent)

    def test_subscription_client_disconnects(self):
        handler = subscription(server, 'io.example.subscribe')
        FakeConnection.connected = False

        def subscribe():
            with self.app.test_request_context(query_string={'start': 3, 'end': 6}):
                handler(FakeConnection)

        subscriber = Thread(target=subscribe)
        subscriber.start()
        subscriber.join()
        self.assertEqual([], FakeConnection.sent)

    def test_subscription_connection_closed_exception(self):
        FakeConnection.exc = ConnectionClosed()
        handler = subscription(server, 'io.example.subscribe')

        def subscribe():
            with self.app.test_request_context(query_string={'start': 3, 'end': 6}):
                handler(FakeConnection)

        subscriber = Thread(target=subscribe)
        subscriber.start()
        subscriber.join()
        self.assertEqual([], FakeConnection.sent)

    @patch('lexrpc.flask_server.SUBSCRIPTION_ITERATOR_TIMEOUT',
           timedelta(milliseconds=100))
    def test_subscription_iterator_timeout(self):
        @server.method('io.example.delayedSubscribe')
        def delayed_subscribe():
            time.sleep(.15)
            yield {'foo': 'bar'}, {}
            time.sleep(.15)
            yield {'foo 2': 'bar'}, {}

        handler = subscription(server, 'io.example.delayedSubscribe')

        def subscribe():
            with self.app.test_request_context():
                handler(FakeConnection)

        subscriber = Thread(target=subscribe)
        subscriber.start()
        subscriber.join()

        self.assertEqual([
            dag_cbor.encode({'foo': 'bar'}) + dag_cbor.encode({}),
            dag_cbor.encode({'foo 2': 'bar'}) + dag_cbor.encode({}),
        ], FakeConnection.sent)

    def test_subscription_http_not_websocket_405s(self):
        resp = self.client.post('/xrpc/io.example.subscribe')
        self.assertEqual(405, resp.status_code)
        self.assertIn('Use websocket', resp.json['message'])

    def test_unknown_subscription(self):
        with self.app.test_request_context():
            subscription(server, 'io.un.known')(FakeConnection)

        self.assertEqual([], FakeConnection.sent)
        self.assertEqual((1011, 'io.un.known not found'), FakeConnection.closed)

    def test_not_implemented_subscription(self):
        with self.app.test_request_context():
            subscription(server, 'io.example.delayedSubscribe')(FakeConnection)

        self.assertEqual([], FakeConnection.sent)
        self.assertEqual((1011, 'io.example.delayedSubscribe not implemented'),
                         FakeConnection.closed)

    def test_subscribers(self):
        start = Barrier(2)
        cont = Barrier(3)

        @server.method('io.example.delayedSubscribe')
        def delayed_subscribe(foo=None):
            start.wait()
            cont.wait()
            yield {}, {}

        handler = subscription(server, 'io.example.delayedSubscribe')

        def subscribe(**kwargs):
            with self.app.test_request_context(**kwargs):
                handler(FakeConnection)

        self.assertEqual({}, flask_server.subscribers)

        first = Thread(target=subscribe, kwargs={
            'query_string': {'foo': 'bar'},
            'headers': {'User-Agent': 'first'},
            'environ_overrides': {'REMOTE_ADDR': '1.2.3.4'},
        })
        first.start()
        start.wait()

        self.assertEqual([
            Subscriber('1.2.3.4', 'first', {'foo': 'bar'}, NOW),
        ], flask_server.subscribers['io.example.delayedSubscribe'])

        start.reset()
        second = Thread(target=subscribe, kwargs={
            'query_string': {'foo': 'baz'},
            'headers': {
                'User-Agent': 'second',
                'X-Forwarded-For': '5.6.7.8, 9.9.9.9'
            },
            'environ_overrides': {'REMOTE_ADDR': '0.0.0.0'},
        })
        second.start()
        start.wait()

        self.assertEqual([
            Subscriber('1.2.3.4', 'first', {'foo': 'bar'}, NOW),
            Subscriber('5.6.7.8', 'second', {'foo': 'baz'}, NOW),
        ], flask_server.subscribers['io.example.delayedSubscribe'])

        cont.wait()
        first.join()
        second.join()
        self.assertEqual(0, len(flask_server.subscribers['io.example.delayedSubscribe']))

    def test_procedure_missing_input(self):
        resp = self.client.post('/xrpc/io.example.procedure')
        self.assertEqual(400, resp.status_code)
        self.assertEqual(
            'io.example.procedure input with value `{}`: missing required property foo',
            resp.json['message'])

        resp = self.client.post('/xrpc/io.example.procedure', json={'bar': 3})
        self.assertEqual(400, resp.status_code)
        self.assertEqual(
            "io.example.procedure input with value `{'bar': 3}`: missing required property foo",
            resp.json['message'])

    def test_procedure_bad_input(self):
        resp = self.client.post('/xrpc/io.example.procedure',
                                json={'foo': 2, 'bar': 3})
        self.assertEqual(400, resp.status_code)
        self.assertEqual(
            'in io.example.procedure, string foo with value `2`: has unexpected type int',
            resp.json['message'])

    def test_procedure_malformed_json_input(self):
        for body in (
                b'nope',
                b'{"foo":',
                b'\xff',
                b'{"foo": {"$link": "nope"}}',
                b'{"foo": {"$link": 5}}',
        ):
            with self.subTest(body=body):
                resp = self.client.post('/xrpc/io.example.procedure', data=body,
                                        content_type='application/json')
                self.assertEqual(400, resp.status_code, resp.get_data(as_text=True))
                self.assertEqual('InvalidRequest', resp.json['error'])
                self.assertEqual('*', resp.headers['Access-Control-Allow-Origin'])

    def test_query_bad_output(self):
        resp = self.client.get('/xrpc/io.example.query')
        self.assertEqual(400, resp.status_code)
        self.assertEqual(
            "io.example.query output with value `{'foo': None, 'bar': 5}`: property foo is not nullable",
            resp.json['message'])

    def test_missing_params(self):
        resp = self.client.post('/xrpc/io.example.params')
        self.assertEqual(400, resp.status_code)
        self.assertEqual(
            'io.example.params parameters with value `{}`: missing required property bar',
            resp.json['message'])

        resp = self.client.post('/xrpc/io.example.params?foo=a')
        self.assertEqual(400, resp.status_code)
        self.assertEqual(
            "io.example.params parameters with value `{'foo': 'a'}`: missing required property bar",
            resp.json['message'])

    def test_raises_valueerror(self):
        @server.method('io.example.valueError')
        def err(input):
            raise ValueError('foo')

        resp = self.client.post('/xrpc/io.example.valueError')
        self.assertEqual(400, resp.status_code)
        self.assertEqual({
            'error': 'InvalidRequest',
            'message': 'foo',
        }, resp.json)

    def test_raises_valueerror_headers(self):
        @server.method('io.example.valueError')
        def err(input):
            err = ValueError('foo')
            err.headers = {'x': 'y'}
            raise err

        resp = self.client.post('/xrpc/io.example.valueError')
        self.assertEqual(400, resp.status_code)
        self.assertEqual({
            'error': 'InvalidRequest',
            'message': 'foo',
        }, resp.json)
        self.assertEqual('y', resp.headers['x'])

    def test_raises_xrpc_error(self):
        @server.method('io.example.xrpcError')
        def err(input):
            raise XrpcError('the message', name='TheName')

        resp = self.client.post('/xrpc/io.example.xrpcError')
        self.assertEqual(400, resp.status_code)
        self.assertEqual({
            'error': 'TheName',
            'message': 'the message',
        }, resp.json)

    def test_raises_xrpc_error_status_headers(self):
        @server.method('io.example.xrpcError')
        def err(input):
            raise XrpcError('the message', name='TheName', status=403,
                            headers={'x': 'y'})

        resp = self.client.post('/xrpc/io.example.xrpcError')
        self.assertEqual(403, resp.status_code)
        self.assertEqual({
            'error': 'TheName',
            'message': 'the message',
        }, resp.json)
        self.assertEqual('y', resp.headers['x'])

    def test_integer_param(self):
        resp = self.client.post('/xrpc/io.example.params?bar=5')
        self.assertEqual(200, resp.status_code, resp.json)

    def test_not_implemented_method(self):
        resp = self.client.get('/xrpc/io.example.xrpcError')
        self.assertEqual(501, resp.status_code)
        self.assertEqual({
            'error': 'MethodNotImplemented',
            'message': 'io.example.xrpcError not implemented',
        }, resp.json)

    def test_undefined_method(self):
        resp = self.client.post('/xrpc/not.de.fined')
        self.assertEqual(501, resp.status_code)
        self.assertEqual({
            'error': 'MethodNotImplemented',
            'message': 'not.de.fined not found',
        }, resp.json)

    def test_encodings(self):
        val = 234892348203948
        val_bytes = val.to_bytes((val.bit_length() + 7) // 8, 'big')
        resp = self.client.post('/xrpc/io.example.encodings', data=val_bytes)
        self.assertEqual(200, resp.status_code)
        self.assertEqual(val + 1, int.from_bytes(resp.get_data(), 'big'))

    def test_redirect(self):
        @server.method('io.example.redirect')
        def redirect(input, status=None, x=None):
            kwargs = {}
            if status:
                kwargs['status'] = status
            if x:
                kwargs['headers'] = {'x': x}
            raise Redirect('http://to/here', **kwargs)

        resp = self.client.post('/xrpc/io.example.redirect')
        self.assertEqual(302, resp.status_code)
        self.assertEqual('http://to/here', resp.headers['Location'])

        resp = self.client.post('/xrpc/io.example.redirect?x=y')
        self.assertEqual(302, resp.status_code)
        self.assertEqual('http://to/here', resp.headers['Location'])
        self.assertEqual('y', resp.headers['x'])


class FallbackTest(TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        cls.server = Server(lexicons=LEXICONS, require_lexicons=False)

        @cls.server.method('io.example.procedure')
        def procedure(input, **params):
            return input

        cls.app = Flask(__name__)
        init_flask(cls.server, cls.app, fallback=lambda nsid: ({'fell': nsid}, 299))

    def setUp(self):
        self.client = self.app.test_client()

    def test_undefined_method(self):
        resp = self.client.post('/xrpc/not.de.fined')
        self.assertEqual(299, resp.status_code)
        self.assertEqual({'fell': 'not.de.fined'}, resp.json)

    def test_defined_but_unregistered_method(self):
        resp = self.client.get('/xrpc/io.example.query?x=y')
        self.assertEqual(299, resp.status_code)
        self.assertEqual({'fell': 'io.example.query'}, resp.json)

    def test_undecodable_params_still_fall_back(self):
        resp = self.client.get('/xrpc/io.example.params?bar=not-an-int')
        self.assertEqual(299, resp.status_code)
        self.assertEqual({'fell': 'io.example.params'}, resp.json)

    def test_registered_method_not_fallen_back(self):
        input = {'foo': 'xyz', 'bar': 3}
        resp = self.client.post('/xrpc/io.example.procedure', json=input)
        self.assertEqual(200, resp.status_code)
        self.assertEqual(input, resp.json)

    def test_cors_preflight_options(self):
        for nsid in 'io.example.procedure', 'not.de.fined':
            resp = self.client.options(f'/xrpc/{nsid}')
            self.assertEqual(200, resp.status_code)
            self.assertEqual('*', resp.headers['Access-Control-Allow-Origin'])
            self.assertEqual('', resp.get_data(as_text=True))

    def test_not_nsid_not_fallen_back(self):
        resp = self.client.post('/xrpc/not_an*nsid')
        self.assertEqual(400, resp.status_code)
        self.assertEqual({
            'error': 'InvalidRequest',
            'message': 'not_an*nsid is not a valid NSID',
        }, resp.json)
