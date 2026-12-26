lexrpc
------

Python implementation of `AT Protocol <https://atproto.com/>`__\ ’s
`XRPC <https://atproto.com/specs/xrpc>`__ +
`Lexicon <https://atproto.com/guides/lexicon>`__. lexrpc includes a
simple `XRPC <https://atproto.com/specs/xrpc>`__ client, server, and
`Flask <https://flask.palletsprojects.com/>`__ web server integration.
All three include full `Lexicon <https://atproto.com/guides/lexicon>`__
support for validating inputs, outputs, and parameters against their
schemas.

Install from `PyPI <https://pypi.org/project/lexrpc/>`__ with
``pip install lexrpc`` or ``pip install lexrpc[flask]``.

License: This project is placed in the public domain. You may also use
it under the `CC0
License <https://creativecommons.org/publicdomain/zero/1.0/>`__.

- `Client <#client>`__
- `Server <#server>`__
- `Flask server <#flask-server>`__
- `Reference
  docs <https://lexrpc.readthedocs.io/en/latest/source/lexrpc.html>`__
- `Release instructions <#release-instructions>`__
- `Changelog <#changelog>`__

Client
------

The lexrpc client let you `call methods dynamically by their
NSIDs <https://atproto.com/guides/lexicon#rpc-methods>`__. To make a
call, first instantiate a
`Client <https://lexrpc.readthedocs.io/en/latest/source/lexrpc.html#lexrpc.client.Client>`__,
then use NSIDs to make calls, passing input as a dict and parameters as
kwargs. Here’s an example of logging into the `official Bluesky
PDS <https://bsky.app/>`__ and fetching the user’s timeline:

.. code:: py

   from lexrpc import Client

   client = Client()
   session = client.com.atproto.server.createSession({
       'identifier': 'snarfed.bsky.social',
       'password': 'hunter2',
   })
   print('Logged in as', session['did'])

   timeline = client.app.bsky.feed.getTimeline(limit=10)
   print('First 10 posts:', json.dumps(timeline, indent=2))

By default, ``Client`` connects to the official ``bsky.social`` PDS and
uses the `official
lexicons <https://github.com/bluesky-social/atproto/tree/main/lexicons/>`__
for ``app.bsky`` and ``com.atproto``. You can connect to a different PDS
or use custom lexicons by passing them to the ``Client`` constructor:

.. code:: py

   lexicons = [
     {
       "lexicon": 1,
       "id": "com.example.my-procedure",
       "defs": ...
     },
     ...
   ]
   client = Client('my.server.com', lexicons=lexicons)
   output = client.com.example.my_procedure({'foo': 'bar'}, baz=5)

Note that ``lexrpc`` does not resolve handles or DID documents to find a
user’s PDS. You can use
`arroba <https://github.com/snarfed/arroba>`__ to do that, eg
`arroba.did.resolve <https://arroba.readthedocs.io/en/stable/source/arroba.html#arroba.did.resolve>`__
and
`resolve_handle <https://arroba.readthedocs.io/en/stable/source/arroba.html#arroba.did.resolve_handle>`__.

Note that ``-`` characters in method NSIDs are converted to ``_``\ s, eg
the call above is for the method ``com.example.my-procedure``.

To call a method with non-JSON (eg binary) input, pass ``bytes`` to the
call instead of a ``dict``, and pass the content type with
``headers={'Content-Type': '...'}``.

`Event stream methods <https://atproto.com/specs/event-stream>`__ with
type ``subscription`` are generators that ``yield`` (header, payload)
tuples sent by the server. They take parameters as kwargs, but no
positional ``input``.

.. code:: py

   for header, msg in client.com.example.count(start=1, end=10):
       print(header['t'])
       print(msg['num'])

Server
------

To implement an XRPC server, use the
`Server <https://lexrpc.readthedocs.io/en/latest/source/lexrpc.html#lexrpc.server.Server>`__
class. It validates parameters, inputs, and outputs. Use the
`method <https://lexrpc.readthedocs.io/en/latest/source/lexrpc.html#lexrpc.server.Server.method>`__
decorator to register method handlers and
`call <https://lexrpc.readthedocs.io/en/latest/source/lexrpc.html#lexrpc.server.Server.call>`__
to call them, whether from your web framework or anywhere else.

.. code:: py

   from lexrpc import Server

   server = Server()

   @server.method('com.example.my-query')
   def my_query(input, num=None):
       output = {'foo': input['foo'], 'b': num + 1}
       return output

   # Extract nsid and decode query parameters from an HTTP request,
   # call the method, return the output in an HTTP response
   nsid = request.path.removeprefix('/xrpc/')
   input = request.json()
   params = server.decode_params(nsid, request.query_params())
   output = server.call(nsid, input, **params)
   response.write_json(output)

You can also register a method handler with
`Server.register <https://lexrpc.readthedocs.io/en/latest/source/lexrpc.html#lexrpc.server.Server.register>`__:

::

   server.register('com.example.my-query', my_query_handler)

If a method has non-JSON (eg binary) input, the positional ``input`` arg
will be ``bytes``. Similarly, for binary output, return ``bytes`` from
your handler.

As with ``Client``, you can use custom lexicons by passing them to the
``Server`` constructor:

::

   lexicons = [
     {
       "lexicon": 1,
       "id": "com.example.myQuery",
       "defs": ...
     },
     ...
   ]
   server = Server(lexicons=lexicons)

`Event stream methods <https://atproto.com/specs/event-stream>`__ with
type ``subscription`` should be generators that ``yield`` frames to send
to the client. `Each
frame <https://atproto.com/specs/event-stream#framing>`__ is a
``(header dict, payload dict)`` tuple that will be DAG-CBOR encoded and
sent to the websocket client. Subscription methods take parameters as
kwargs, but no positional ``input``.

::

   @server.method('com.example.count')
   def count(start=None, end=None):
       for num in range(start, end):
           yield {'num': num}

Flask server
------------

To serve XRPC methods in a
`Flask <https://flask.palletsprojects.com/>`__ web app, first install
the lexrpc package with the ``flask`` extra, eg
``pip install lexrpc[flask]``. Then, instantiate a
`Server <https://lexrpc.readthedocs.io/en/latest/source/lexrpc.html#lexrpc.server.Server>`__
and register method handlers as described above. Finally, attach the
server to your Flask app with
`flask_server.init_flask <https://lexrpc.readthedocs.io/en/latest/source/lexrpc.html#lexrpc.flask_server.init_flask>`__.

.. code:: py

   from flask import Flask
   from lexrpc.flask_server import init_flask

   # instantiate a Server like above
   server = ...

   app = Flask('my-server')
   init_flask(server, app)

This configures the Flask app to serve the methods registered with the
lexrpc server `as per the spec <https://atproto.com/specs/xrpc#path>`__.
Each method is served at the path ``/xrpc/[NSID]``, procedures via POSTs
and queries via GETs. Parameters are decoded from query parameters,
input is taken from the JSON HTTP request body, and output is returned
in the JSON HTTP response body. The ``Content-Type`` response header is
set to ``application/json``.

Release instructions
--------------------

Here’s how to package, test, and ship a new release.

1.  Pull from remote to make sure we’re at head.
    ``sh  git checkout main  git pull``

2.  Run the unit tests.
    ``sh  source .venv/bin/activate.csh  python -m unittest discover  python -m unittest lexrpc/tests/hypothesis/*.py``

3.  Bump the version number in ``pyproject.toml`` and ``docs/conf.py``.
    ``git grep`` the old version number to make sure it only appears in
    the changelog. Change the current changelog entry in ``README.md``
    for this new version from *unreleased* to the current date.

4.  Build the docs. If you added any new modules, add them to the
    appropriate file(s) in ``docs/source/``. Then run
    ``./docs/build.sh``. Check that the generated HTML looks fine by
    opening ``docs/_build/html/index.html`` and looking around.

5.  

    .. code:: sh

       setenv ver X.Y
       git commit -am "release v$ver"

6.  Upload to `test.pypi.org <https://test.pypi.org/>`__ for testing.
    ``sh  uv build  twine upload -r pypitest dist/lexrpc-$ver.tar.gz dist/lexrpc-$ver-py3-none-any.whl``

7.  Install from test.pypi.org.
    ``sh  cd /tmp  python -m venv .venv  source .venv/bin/activate.csh  pip uninstall lexrpc # make sure we force pip to use the uploaded version  'pip' install -i https://test.pypi.org/simple --extra-index-url https://pypi.org/simple lexrpc==$ver``

8.  Smoke test that the code trivially loads and runs.
    ``sh  python  # run test code below`` Test code to paste into the
    interpreter: \`py from lexrpc import Server

    server = Server(lexicons=[{ ‘lexicon’: 1, ‘id’: ‘io.example.ping’,
    ‘defs’: { ‘main’: { ‘type’: ‘query’, ‘description’: ‘Ping the
    server’, ‘parameters’: { ‘type’: ‘params’, ‘properties’: {‘message’:
    {‘type’: ‘string’}}, }, ‘output’: { ‘encoding’: ‘application/json’,
    ‘schema’: { ‘type’: ‘object’, ‘required’: [‘message’], ‘properties’:
    {‘message’: { ‘type’: ‘string’ }}, }, }, }, }, }])

    @server.method(‘io.example.ping’) def ping(input, message=’‘):
    return {’message’: message}

    print(server.call(‘io.example.ping’, {}, message=‘hello world’))
    \``\`

9.  Tag the release in git. In the tag message editor, delete the
    generated comments at bottom, leave the first line blank (to omit
    the release “title” in github), put ``### Notable changes`` on the
    second line, then copy and paste this version’s changelog contents
    below it.
    ``sh  git tag -a v$ver --cleanup=verbatim  git push && git push --tags``

10. `Click here to draft a new release on
    GitHub. <https://github.com/snarfed/lexrpc/releases/new>`__ Enter
    ``vX.Y`` in the *Tag version* box. Leave *Release title* empty. Copy
    ``### Notable changes`` and the changelog contents into the
    description text box.

11. Upload to `pypi.org <https://pypi.org/>`__!
    ``sh  twine upload dist/lexrpc-$ver.tar.gz dist/lexrpc-$ver-py3-none-any.whl``

12. `Wait for the docs to build on Read the
    Docs <https://readthedocs.org/projects/lexrpc/builds/>`__, then
    check that they look ok.

13. On the `Versions
    page <https://readthedocs.org/projects/lexrpc/versions/>`__, check
    that the new version is active, If it’s not, activate it in the
    *Activate a Version* section.

Changelog
---------

3.1 - 2026-12-26
~~~~~~~~~~~~~~~~

- ``Base``:

  - Speed up constructor from ~8ms to ~13µs by not copying or validating
    bundled lexicons.
  - Bug fix for lexicon validation for the ``record``, ``parameters``,
    ``input``, ``output``, and ``message`` fields.

- ``client``:

  - Add ``set_user_agent`` to set the default ``User-Agent`` header for
    all new ``Client``\ s.

- ``Client``, ``Server``: don’t log credentials: ``Authorization``
  headers, ``auth`` objects, or the inputs and outputs of
  ``com.atproto.server.*`` and ``com.atproto.identity.signPlcOperation``
  methods.
- Updated bundled lexicons:

  - ``app.bsky``, ``chat.bsky``, and ``network.bsky``, from
    `bluesky-social/bsky@297ceac <https://github.com/bluesky-social/bsky/commit/297ceaccce68f93dcef1e2269eb5fca16bf7f2ed>`__.
  - ``com.atproto`` and ``tools.ozone``, from
    `bluesky-social/atproto@b43dd14 <https://github.com/bluesky-social/atproto/commit/b43dd14e0b1ca2aff9d6470d9a5d726c9be301fb>`__.

.. _section-1:

3.0 - 2026-10-18
~~~~~~~~~~~~~~~~

*Breaking changes:*

- ``flask_server``: `ATProto-decode JSON
  input <https://atproto.com/specs/data-model#relationship-with-dasl-and-ipld>`__,
  so methods receive native ``CID`` and ``bytes`` values instead of
  ``$link`` and ``$bytes`` dicts. (Also encode methods’ output the same
  way, as ATProto JSON, but that’s backward compatible. Details below.)

*Non-breaking changes:*

- ``Client``, ``Server``: new ``require_lexicons`` kwarg, defaults to
  ``True``. If ``False``, records with missing or unknown lexicons are
  skipped during validation instead of raising ``NotImplementedError``.
- Schema validation:

  - ``Base.validate``: new ``ignore`` kwarg, a sequence of property
    names to skip validating or truncating, anywhere in the record.
  - Fix ``ref`` type validation to accept string values that match their
    ``ref``, eg token refs inside arrays or unions.
  - Fix ``minimum``/``maximum`` schema constraint of ``0``.
  - ``truncate``: truncate string values inside arrays.
  - Fix crash on values with unexpected types when ``truncate`` is on
    but ``validate`` is off, and on non-object ``parameters`` values.
  - Fail on float values, which aren’t in the `data
    model <https://atproto.com/specs/data-model>`__
  - Support the new `space`` lexicon
    type <https://github.com/bluesky-social/proposals/tree/main/0016-permissioned-data#space-type-declarations>`__
    and `space-ref`` string
    format <https://github.com/bluesky-social/proposals/tree/main/0016-permissioned-data#addressing>`__,
    and allow space ``at://`` URIs in the ``at-uri`` format.

- ``Base.decode_params``: decode array values using their ``items``
  type.
- ``XrpcError``: new ``status`` and ``headers`` kwargs. ``flask_server``
  uses them in the HTTP response.
- ``Server.method``, ``Server.register``: new ``override`` kwarg that
  allows replace an existing method.
- ``flask_server``:

  - ``init_flask``: new ``fallback`` kwarg, a callable that handles
    methods the ``Server`` doesn’t implement instead of returning
    ``MethodNotImplemented``. Useful for `ATservice
    proxying <https://atproto.com/specs/xrpc#service-proxying>`__.
  - Serve ``OPTIONS`` CORS preflight requests for methods without
    lexicons, and for subscriptions.
  - `ATProto-encode JSON
    output <https://atproto.com/specs/data-model#relationship-with-dasl-and-ipld>`__,
    so methods can return native ``CID`` and ``bytes`` values, which are
    encoded as ``$link`` and ``$bytes``.

- Bundle new lexicons:

  - `Blacksky <https://blacksky.community/>`__
    (``community.blacksky.assembly``), from
    `blacksky-algorithms/assembly.blacksky.community@e95bd1f <https://github.com/blacksky-algorithms/assembly.blacksky.community/commit/e95bd1f4039e004115cd31f14d928ce5708fe83f>`__.
  - `Grain <https://grain.social/>`__ (``social.grain``), from
    `grain.social/grain@319af78 <https://tangled.org/grain.social/grain@319af78544239cdb0217d032e89c52dcd8595f0e>`__.
  - `Spark Social <https://sprk.so/>`__ (``so.sprk``), from
    `sprksocial/server@3f4728d <https://github.com/sprksocial/server@3f4728db308b82ffa63a30cb28224af5beb406f6>`__.

.. _section-2:

2.2 - 2026-06-29
~~~~~~~~~~~~~~~~

- Schema validation:

  - Fix crash (``KeyError``) when validating a ``blob`` value inside an
    open union; now raises ``ValidationError`` for invalid blob refs.

- ``client``:

  - For websocket event streams, close the websocket connection when a
    non-``ConnectionClosed`` exception is raised.
  - Use the lexicon method’s ``input.encoding`` as the ``Content-Type``
    request header.
  - ``Client.__init__``: new ``requests_session`` kwarg, an optional
    :class:``requests.Session`` to use for HTTP requests.

- ``server``:

  - ``Server.call``: unknown parameters not in the lexicon are now
    silently ignored instead of raising ``ValidationError``.
    `Background. <https://github.com/bluesky-social/atproto/discussions/5094>`__

- ``flask_server``:

  - Close websocket connections with reason 1011 for unknown/not
    implemented endpoint NSIDs.

- Update bundled lexicons:

  - Bluesky PBC’s (``app.bsky.*`` etc) at
    `cf4843c <https://github.com/bluesky-social/atproto/commit/cf4843c339396e98fc0191b5c7ccf8db2e48da5b>`__
  - `site.standard.* <https://standard.site/>`__ at
    `549453e <https://tangled.org/standard.site/lexicons/commit/549453e37a4e15e8318f5b7655b230d0925b9e02>`__
  - `lexicon.community.* <https://lexicon.community/>`__ at
    `91c50cb <https://github.com/lexicon-community/lexicon/commit/91c50cbd84a9da8014332a6e37812c276889c8ac>`__

.. _section-3:

2.1 - 2026-02-06
~~~~~~~~~~~~~~~~

- Bundle new lexicons:

  - `lexicon.community.* <https://lexicon.community/>`__, as of
    `2bf2cbb <https://github.com/lexicon-community/lexicon/commit/2bf2cbbfd3058d710f8c468307ef7e003bc22383>`__.
  - `site.standard.* <https://standard.site/>`__, `from
    lexicon.garden <https://lexicon.garden/identity/did:plc:re3ebnp5v7ffagz6rb6xfei4>`__,
    as of 2026-02-03.

- Update bundled Bluesky PBC lexicons (``app.bsky``, ``com.atproto``,
  etc.) as of
  `19ecf5f <https://github.com/bluesky-social/atproto/commit/19ecf5f76ae0d88c1963211a76920e00eecdd965>`__.
- ``base.load_lexicons``: ignore non-lexicon files.
- Schema validation:

  - For the ``uri`` string format, handle URLs with brackets (eg ``]``)
    in the hostname, eg ``https://example.com]``.
  - Don’t require ``$type`` in event stream subscription payloads.
  - Bug fixes for unions and arrays.
  - Ignore ``maxGraphemes`` on non-string fields.
  - Allow ``type: permission-set``.

.. _section-4:

2.0 - 2025-09-13
~~~~~~~~~~~~~~~~

*Breaking changes:*

- For queries with non-JSON outputs, ``Client.call`` now returns
  ``requests.Response`` instead of the raw output bytes. This gives
  callers access to the HTTP response headers, including
  ``Content-Type``.

Non-breaking changes:

- ``Client``:

  - Handle non-JSON output encodings.
  - Don’t attempt to refresh access token when a
    ``com.atproto.identity`` procedure fails, eg when the PLC code is
    wrong.
  - Accept arbitrary ``kwargs`` in the ``Client`` constructor, pass them
    through to ``requests.get``/``post``.

- ``flask_server``:

  - ``init_flask``: add ``limit_ips`` kwarg for whether to allow more
    than one connection to event stream subscription methods per client
    IP.

.. _section-5:

1.1 - 2025-03-13
~~~~~~~~~~~~~~~~

- Schema validation:

  - Validate subscription (event stream websocket) parameters and output
    message payloads in both ``Client`` and ``Server``.
  - When ``truncate`` is set, recurse into refs and arrays to truncate
    their string properties as necessary too.
  - Allow digits in NSID name (last segment)
    (`background <https://github.com/bluesky-social/atproto-website/pull/402>`__).

- ``Server``: raise ``ValidationError`` on unknown parameters.

  - [STRIKEOUT:Don’t allow ``#main`` in ``$type``
    (]\ `bluesky-social/atproto#1968 <https://github.com/bluesky-social/atproto/discussions/1968>`__\ [STRIKEOUT:).]
  - Bug fix for open unions, allow types that aren’t in ``refs``.

- ``Client``:

  - Include headers in websocket connections for event streams.
  - Add new ``auth`` constructor kwarg to support any ``requests`` auth
    instance, eg ``requests_oauth2client.DPoPToken``.

- ``server``:

  - ``Redirect``: Add ``headers`` kwarg.

- ``flask_server``:

  - Interpret second positional arg to ``ValueError`` and
    ``ValidationError``, ie ``err.args[1]``, as a dict of additional
    HTTP headers to return with the HTTP 400 response.

.. _section-6:

1.0 - 2024-10-14
~~~~~~~~~~~~~~~~

- Add full `lexicon schema
  validation <https://atproto.com/specs/lexicon>`__ for records and XRPC
  method parameters, input, and output. Includes primitive and
  ``object`` types, ``ref``\ s and ``union``\ s, string formats,
  type-specific constraints, etc.
- Dependencies: start to switch from ``dag-cbor`` to ``libipld``, for
  performance.
- ``client``:

  - Add new ``decode`` kwarg to subscription methods to control whether
    DAG-CBOR messages should be decoded into native dicts for header and
    payload.

- ``flask_server``: add new top-level ``subscribers`` attr that tracks
  clients connected (subscribed) to each event stream.
- ``server``:

  - Add ``status`` param to ``Redirect``.

.. _section-7:

0.7 - 2024-06-24
~~~~~~~~~~~~~~~~

- Fix websocket subscription server hang with blocking server XRPC
  methods due to exhausting worker thread pool
  (`#8 <https://github.com/snarfed/lexrpc/issues/8>`__).
- Add ``truncate`` kwarg to ``Client`` and ``Server`` constructors to
  automatically truncate (ellipsize) string values that are longer than
  their ``maxGraphemes`` or ``maxLength`` in their lexicon. Defaults to
  ``False``.
- Add new ``base.XrpcError`` exception type for named errors in method
  definitions.
- ``flask_server``:

  - Handle ``base.XrpcError``, convert to `JSON error
    response <https://atproto.com/specs/xrpc#error-responses>`__ with
    ``error`` and ``message`` fields.

- ``Client``:

  - Bug fix for calls with binary inputs that refresh the access token.
    Calls with binary input now buffer the entire input in memory.
    (`snarfed/bridgy#1670 <https://github.com/snarfed/bridgy/issues/1670>`__)
  - Bug fix: omit null (``None``) parameters instead of passing them
    with string value ``None``.

- Update bundled ``app.bsky`` and ``com.atproto`` lexicons, as of
  `bluesky-social/atproto@15cc6ff37c326d5c186385037c4bfe8b60ea41b1 <https://github.com/bluesky-social/atproto/commit/15cc6ff37c326d5c186385037c4bfe8b60ea41b1>`__.

.. _section-8:

0.6 - 2024-03-16
~~~~~~~~~~~~~~~~

- Drop ``typing-extensions`` version pin now that `typing-validation has
  been updated to be compatible with
  it <https://github.com/hashberg-io/typing-validation/issues/1>`__.
- Update bundled ``app.bsky`` and ``com.atproto`` lexicons, as of
  `bluesky-social/atproto@f45eef3 <https://github.com/bluesky-social/atproto/commit/f45eef3414f8827ba3a6958a7040c7e38bfd6282>`__.

.. _section-9:

0.5 - 2023-12-10
~~~~~~~~~~~~~~~~

- ``Client``:

  - Support binary request data automatically based on input type, eg
    ``dict`` vs ``bytes``.
  - Add new ``headers`` kwarg to ``call`` and auto-generated lexicon
    method calls, useful for providing an explicit ``Content-Type`` when
    sending binary data.
  - Bug fix: don’t infinite loop if ``refreshSession`` fails.
  - Other minor authentication bug fixes.

.. _section-10:

0.4 - 2023-10-28
~~~~~~~~~~~~~~~~

- Bundle `the official
  lexicons <https://github.com/bluesky-social/atproto/tree/main/lexicons/>`__
  for ``app.bsky`` and ``com.atproto``, use them by default.
- ``Base``:

  - Expose lexicons in ``defs`` attribute.

- ``Client``:

  - Add minimal auth support with ``access_token`` and ``refresh_token``
    constructor kwargs and ``session`` attribute. If you use a
    ``Client`` to call ``com.atproto.server.createSession`` or
    ``com.atproto.server.refreshSession``, the returned tokens will be
    automatically stored and used in future requests.
  - Bug fix: handle trailing slash on server address, eg
    ``http://ser.ver/`` vs ``http://ser.ver``.
  - Default server address to official ``https://bsky.social`` PDS.
  - Add default ``User-Agent: lexrpc (https://lexrpc.readthedocs.io/)``
    request header.

- ``Server``:

  - Add new ``Redirect`` class. Handlers can raise this to indicate that
    the web server should serve an HTTP redirect. `Whether this is
    official supported by the XRPC spec is still
    TBD. <https://github.com/bluesky-social/atproto/discussions/1228>`__

- ``flask_server``:

  - Return HTTP 405 error on HTTP requests to subscription (websocket)
    XRPCs.
  - Support the new ``Redirect`` exception.
  - Add the ``error`` field to the JSON response bodies for most error
    responses.

.. _section-11:

0.3 - 2023-08-29
~~~~~~~~~~~~~~~~

- Add array type support.
- Add support for non-JSON input and output encodings.
- Add ``subscription`` method type support over websockets.
- Add ``headers`` kwarg to ``Client`` constructor.
- Add new ``Server.register`` method for manually registering handlers.
- Bug fix for server ``@method`` decorator.

.. _section-12:

0.2 - 2023-03-13
~~~~~~~~~~~~~~~~

Bluesky’s Lexicon design and schema handling is still actively changing,
so this is an interim release. It generally supports the current lexicon
design, but not full schema validation yet. I’m not yet trying to fast
follow the changes too closely; as they settle down and stabilize, I’ll
put more effort into matching and fully implementing them. Stay tuned!

*Breaking changes:*

- Fully migrate to `new lexicon
  format <https://github.com/snarfed/atproto/commit/63b9873bb1699b6bce54e7a8d3db2fcbd2cfc5ab>`__.
  Original format is no longer supported.

.. _section-13:

0.1 - 2022-12-13
~~~~~~~~~~~~~~~~

Initial release!

Tested interoperability with the ``lexicon``, ``xprc``, and
``xrpc-server`` packages in
`bluesky-social/atproto <https://github.com/bluesky-social/atproto>`__.
Lexicon and XRPC themselves are still very early and under active
development; caveat hacker!
