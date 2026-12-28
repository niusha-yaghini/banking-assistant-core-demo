"""Transactional persistent state for the OFFLINE SIMULATOR, not a bank ledger.
Indexed state rows share one SQLite transaction for each simulator mutation.
Forward mode does not instantiate this store.
"""
from __future__ import annotations
import copy
import hashlib
import json
import os
import sqlite3
import time
import threading
from . import state_rows
from contextlib import contextmanager, closing
from pathlib import Path


def digest(value): return hashlib.sha256(value.encode('utf-8')).hexdigest()
def password_hash(value, salt=None):
    salt=salt or os.urandom(16).hex()
    hashed=hashlib.pbkdf2_hmac('sha256',value.encode(),bytes.fromhex(salt),120000).hex()
    return salt+':'+hashed

def password_matches(value, encoded):
    import hmac
    return hmac.compare_digest(password_hash(value,encoded.split(':')[0]),encoded)

def _enable_wal(db):
    # Two initializers upgrading a fresh database can get SQLITE_BUSY even
    # when a native busy handler is set. Give this transition its own bounded
    # wait, then restore the transaction handler before the first write.
    timeout_ms = db.execute('PRAGMA busy_timeout').fetchone()[0]
    deadline = time.monotonic() + timeout_ms / 1000
    delay = .005
    db.execute('PRAGMA busy_timeout=0')
    try:
        while True:
            try:
                db.execute('PRAGMA journal_mode=WAL').fetchone()
                return
            except sqlite3.OperationalError as error:
                code = getattr(error, 'sqlite_errorcode', 0) & 0xff
                remaining = deadline - time.monotonic()
                if code not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED) or remaining <= 0:
                    raise
                time.sleep(min(delay, remaining))
                delay = min(delay * 2, .2)
    finally:
        db.execute(f'PRAGMA busy_timeout={timeout_ms}')


class StateStore:
    def __init__(self,path,fixture_file,seed_profile="baseline"):
        self.path=str(Path(path).resolve())
        self._timing_lock = threading.Lock()
        self._timing_started_ns = time.time_ns()
        self._auth_timings = {op: dict(count=0, lock_ms=0., load_ms=0., validate_dispatch_ms=0.,
                                       write_ms=0., commit_ms=0.) for op in ('get_token','login_um')}
        Path(self.path).parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        with closing(self.connect()) as db, db:
            _enable_wal(db)
            db.execute('BEGIN IMMEDIATE')
            schema = db.execute("SELECT type FROM sqlite_master WHERE name='state'").fetchone()
            partitioned = schema == ('view',)
            if schema is None:
                db.execute('CREATE TABLE state (id INTEGER PRIMARY KEY CHECK(id=1), data TEXT NOT NULL)')
            fixtures=None
            new_state = not partitioned and not db.execute('SELECT 1 FROM state WHERE id=1').fetchone()
            if new_state:
                fixtures=json.loads(Path(fixture_file).read_text(encoding='utf-8'))
                if fixtures.get('simulationOnly') is not True or not fixtures.get('users'):
                    raise ValueError('Only explicitly marked synthetic simulator fixtures are accepted')
                state={'users':{},'sessions':{},'otps':{},'verified':{},'pending':{},'payments':{},'references':{},
                       'transactions':{},'ledger':[],'next_id':1,'version':1}
                for index,u in enumerate(fixtures['users'],1):
                    user=copy.deepcopy(u)
                    national=user.pop('nationalCode')
                    user['password_hash']=password_hash(user.pop('password'))
                    user['active']=True;user['id']=index;user['saved_loans']={};user['saved_cards']={}
                    for c in user['cards']:
                        c['_cvv_hash']=password_hash(c.pop('_cvv2'))
                    state['users'][national]=user
                db.execute('INSERT INTO state VALUES(1,?)',(json.dumps(state,ensure_ascii=False),))
            from .sim_v21.state import migrate
            if partitioned:
                # Fixture migrations touch business state and users only.
                existing = state_rows.load_business(db)
                state = existing.data
            else:
                state = json.loads(db.execute('SELECT data FROM state WHERE id=1').fetchone()[0])
            from .sim_v22.state import migrate as migrate_v22
            changed_v21=migrate(state)
            changed_v22=migrate_v22(state)
            from .external_destinations import migrate as migrate_external_destinations
            changed_external=migrate_external_destinations(state)
            # Existing databases stay usable if their seed file is absent; only
            # an explicit valid local-demo extension can add the second loan.
            if fixtures is None and Path(fixture_file).is_file():
                try:fixtures=json.loads(Path(fixture_file).read_text(encoding='utf8'))
                except (OSError,ValueError):fixtures=None
            from .external_destinations import migrate_seeded_contacts
            changed_contacts=migrate_seeded_contacts(state,fixtures)
            from .demo_loans import migrate as migrate_demo_loans
            changed_demo_loans=migrate_demo_loans(state,fixtures)
            from .demo_funding import migrate as migrate_demo_funding
            changed_funding=migrate_demo_funding(state,fixtures)
            from .demo_identity import install as install_demo_identity
            changed_identity = install_demo_identity(state, fixtures)
            from .demo_statement_history import install as install_demo_history
            from .rich_demo import install as install_rich, credentials
            from .demo_v2 import install as install_showcase
            rich = seed_profile in {"rich-v1", "rich-v2"}
            changed_rich = install_rich(state, fixtures, new_state, include_postings=seed_profile == "rich-v1") if rich else False
            changed_showcase = install_showcase(state, fixtures) if seed_profile == "rich-v2" else False
            changed_history = install_demo_history(state, fixtures)
            changed_credentials = credentials(state, fixtures)
            if not partitioned:
                state_rows.install(db, state)
            elif any((changed_v21, changed_v22, changed_external, changed_contacts, changed_demo_loans,
                      changed_funding, changed_identity, changed_history, changed_rich, changed_showcase, changed_credentials)):
                existing.save(db)
            db.commit()
        os.chmod(self.path,0o600)

    def connect(self):
        db=sqlite3.connect(self.path,timeout=10,isolation_level=None)
        db.execute('PRAGMA busy_timeout=10000')
        return db

    @contextmanager
    def transaction(self, operation=None, *, bearer='', principal=None, verify_seconds=0., tracked=False,
                    quote_quota=None):
        db = self.connect()
        started = time.perf_counter()
        try:
            db.execute('BEGIN IMMEDIATE')
            locked = time.perf_counter()
            token_key = digest(bearer)
            scope = 'transfer_quote_with_summary' if quote_quota is not None else operation
            loaded = state_rows.load(db, scope, token_key, principal)
            decoded = time.perf_counter()
            if tracked and '_sophia_operations_v1' not in loaded.parts:
                # Some quote/inquiry scopes deliberately omit unrelated business
                # data, but every tracked phase must see its prior receipts.
                saved = db.execute('SELECT v FROM sim_state_parts WHERE k=?',
                                   ('_sophia_operations_v1',)).fetchone()
                if saved is not None:
                    loaded.parts['_sophia_operations_v1'] = saved[0]
                    loaded.data['_sophia_operations_v1'] = json.loads(saved[0])
            if quote_quota is not None:
                at, window, rail_kinds = quote_quota
                owner = loaded.data['sessions'].get(token_key, {}).get('owner')
                loaded.data['transactions'] = state_rows.QuotaBookings.read(
                    db, owner, at, window, rail_kinds, include_incoming=True)
            yield loaded if tracked else loaded.data
            if quote_quota is not None:
                # The summary is a view used by validation, never a journal write.
                loaded.data.pop('transactions', None)
            dispatched = time.perf_counter()
            loaded.save(db)
            saved = time.perf_counter()
            db.commit()
            if operation in ('get_token', 'login_um'):
                committed = time.perf_counter()
                with self._timing_lock:
                    stats = self._auth_timings[operation]
                    stats['count'] += 1
                    stats['lock_ms'] += (locked-started)*1000
                    stats['load_ms'] += (decoded-locked)*1000
                    stats['validate_dispatch_ms'] += (verify_seconds + dispatched-decoded)*1000
                    stats['write_ms'] += (saved-dispatched)*1000
                    stats['commit_ms'] += (committed-saved)*1000
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def auth_timing(self):
        with self._timing_lock:
            return {'scope': 'SIMULATOR_PROCESS_COMPLETED_AUTH', 'process_started_ns': self._timing_started_ns, 'operations': {
                op: {key: round(value, 3) for key, value in stats.items()}
                for op, stats in self._auth_timings.items()}}

    def ready(self):
        with closing(self.connect()) as db:
            return db.execute("SELECT 1 FROM sim_state_parts LIMIT 1").fetchone() is not None

    def limit_snapshot(self, bearer, at, window, rail_kinds):
        """Read grants, reservations and booked totals from a single WAL snapshot."""
        with closing(self.connect()) as db:
            db.execute('BEGIN')
            token_key = digest(bearer)
            state = state_rows.load(db, 'quota_with_summary', token_key).data
            session = state['sessions'].get(token_key, {})
            state['transactions'] = state_rows.QuotaBookings.read(
                db, session.get('owner'), at, window, rail_kinds)
            return state

    @contextmanager
    def statement_snapshot(self, bearer):
        """Authenticate, resolve accounts and select the page from one WAL version."""
        with closing(self.connect()) as db:
            db.execute('BEGIN')
            state = state_rows.load(db, 'statement_page', digest(bearer)).data
            state['ledger'] = state_rows.StatementLedger(db)
            yield state

    def snapshot(self, operation=None, bearer=''):
        """Read all needed records from one consistent WAL snapshot."""
        with closing(self.connect()) as db:
            db.execute('BEGIN')
            return state_rows.load(db, operation, digest(bearer)).data
