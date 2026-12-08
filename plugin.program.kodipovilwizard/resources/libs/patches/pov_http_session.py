"""Defer POV's shared HTTP clients until a client is actually used.

Cached directories need adapters configured at import time, but no network
client. Replay those mounts into the unmodified upstream session, including
its timeouts, retry classes, default headers and low-level pool. All other
attributes immediately delegate to that same native implementation.
"""
import hashlib
import sys
import threading
import types

# The digests pin the module side of the contract: everything the proxy
# assumes (session, http, HTTPAdapter, Retry, retry, http.connection_pool_kw,
# TimeoutSession, TokenBucket) is defined in that one file, executed from
# those same bytes; any other bytes fall back to stock POV. The caller side --
# POV's other files using session/http only as `X.attr`, HTTPAdapter(...)
# only in session.mount(...), Retry(...) only inside HTTPAdapter(...),
# TokenBucket(...) only as a module-level name used as `X.attr` -- is checked
# on every official POV before its pin moves (.github/scripts/
# verify_pov_patches.audit_session_callers), and a session.py matching none of
# these digests stops the pin too. The hand-kept POV version list this
# replaced cost a Wizard update per POV release (6.10.17-6.10.19).
# 6.10.16 moved the same bytes to modules/session.py (imported as
# modules.session); the hook passes that path and module name.
# 6.12 added an ssl context, a module-level Timeout and TokenBucket (TMDb's
# rate limiter, built by tmdb_api at import): the first file still serves a
# device whose POV is older.
SESSION_SHA256 = (
    '4f9ece685c857d6f0f596c290dd78cf04b237ca852539fb65be3e9df845bfc2c',  # 6.10.16-6.11.04
    '11bd48ee23ae9b7484a642a3e8d99d675bb0547f8dd5c993cc456feb87352edd',  # 6.12.02
    'a91252d491016e398ab6743b7b60252361c85fd79512849b9b32d92e1885eb20',  # 6.12.06 (imports reordered)
)
_install_lock = threading.Lock()


def _bounded_retry(retry):
    # Upstream total=None + unset error counters permits endless retries
    # (including TLS failures). Keep its status retry, delay and method rules,
    # but let a failed provider return to the UI. Explicit finite totals stay.
    if retry.total is None:
        return retry.new(total=2, connect=1 if retry.connect is None else retry.connect,
                         read=1 if retry.read is None else retry.read,
                         other=0 if retry.other is None else retry.other)
    return retry


class _Constructor:
    def __init__(self, owner, name, args, kwargs):
        self._owner = owner
        self._name = name
        self._args = args
        self._kwargs = kwargs
        self._value = None

    def resolve(self):
        with self._owner.lock:
            if self._value is None:
                module = self._owner.load()
                self._value = getattr(module, self._name)(
                    *self._owner.arguments(self._args), **self._owner.arguments(self._kwargs))
                if self._name == 'Retry':
                    self._value = _bounded_retry(self._value)
            return self._value

    def __getattr__(self, name):
        return getattr(self.resolve(), name)


class _Client:
    def __init__(self, owner, name):
        self._owner = owner
        self._name = name
        self._mounts = []
        self._value = None

    def resolve(self):
        with self._owner.lock:
            if self._value is None:
                value = getattr(self._owner.load(), self._name)
                for prefix, adapter in self._mounts:
                    value.mount(prefix, self._owner.arguments(adapter))
                self._mounts.clear()
                self._value = value
            return self._value

    def mount(self, prefix, adapter):
        with self._owner.lock:
            if self._value is None:
                self._mounts.append((prefix, adapter))
            else:
                self._value.mount(prefix, self._owner.arguments(adapter))

    def request(self, *args, **kwargs):
        # A caller can capture this bound method (e.g. Trakt's reauth hook)
        # without loading either HTTP library until the request is sent.
        return self.resolve().request(*args, **kwargs)

    def __getattr__(self, name):
        return getattr(self.resolve(), name)

    def __setattr__(self, name, value):
        if name.startswith('_'):
            object.__setattr__(self, name, value)
        else:
            setattr(self.resolve(), name, value)


class _SessionModule(types.ModuleType):
    def __init__(self, path, source, name='session'):
        super().__init__(name)
        self.__file__ = path
        self._source = source
        self.lock = threading.RLock()
        self._native = None
        self.session = _Client(self, 'session')
        self.http = _Client(self, 'http')
        self.HTTPAdapter = lambda *args, **kwargs: _Constructor(self, 'HTTPAdapter', args, kwargs)
        self.Retry = lambda *args, **kwargs: _Constructor(self, 'Retry', args, kwargs)
        # 6.12: tmdb_api builds its rate limiter at import; the native one is
        # made at its first use (limiter.acquire()), like the client itself.
        self.TokenBucket = lambda *args, **kwargs: _Constructor(self, 'TokenBucket', args, kwargs)

    def arguments(self, value):
        if isinstance(value, _Constructor):
            return value.resolve()
        if isinstance(value, dict):
            return {k: self.arguments(v) for k,v in value.items()}
        if isinstance(value, tuple):
            return tuple(self.arguments(v) for v in value)
        if isinstance(value, list):
            return [self.arguments(v) for v in value]
        return value

    def load(self):
        with self.lock:
            if self._native is None:
                import importlib.util
                # A distinct name leaves the shared proxy stable while worker
                # threads import it. Execute the original file, not a copied
                # HTTP implementation or a modified requests namespace.
                spec = importlib.util.spec_from_file_location('_povil_native_session', self.__file__)
                module = importlib.util.module_from_spec(spec)
                # Use the bytes verified at installation. A concurrent host
                # update must not switch the client contract halfway through
                # this invocation's deferred initialization.
                exec(compile(self._source, self.__file__, 'exec'), module.__dict__)
                module.retry = _bounded_retry(module.retry)
                module.http.connection_pool_kw['retries'] = module.retry
                sys.modules[spec.name] = module
                self._native = module
            return self._native

    def __getattr__(self, name):
        # Python probes package metadata during `from session import ...`.
        # Such probes must not defeat lazy loading of this plain module.
        if name.startswith('__'):
            raise AttributeError(name)
        return getattr(self.load(), name)


def pov_version():
    """Kept for the hooks already in POV's files, which pass it to install().

    install() ignores the version, so this no longer asks Kodi (it ran twice
    per POV invocation, once per hooked indexer).
    """
    return ''


def install(path, version='', name='session'):
    """Only the verified upstream contract is deferred; other hosts pass through.

    `version` is ignored: hooks already in POV's files still pass it.
    """
    with _install_lock:
        if name in sys.modules:
            return False
        try:
            with open(path, 'rb') as handle:
                source = handle.read()
                digest = hashlib.sha256(source.replace(b'\r\n', b'\n')).hexdigest()
            if digest not in SESSION_SHA256:
                return False
        except OSError:
            return False
        sys.modules[name] = _SessionModule(path, source, name)
        return True
