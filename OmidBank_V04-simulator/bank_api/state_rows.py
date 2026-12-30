"""Indexed storage behind the offline simulator's legacy state dictionary.

The state view is retained for existing maintenance tools and snapshots.
Normal requests address the partitioned tables directly. User and token rows
are individual records; ledger/operation journals retain their exact formats.
"""
import json
from itertools import islice
from .external_destinations import KEY as EXTERNAL_DIRECTORY
from .demo_loans import STATE_KEY as LOAN_STATE
from .demo_identity import STATE_KEY as DEMO_ALIASES
from .demo_v2 import MARKER as SHOWCASE_PROFILE


PARTS = 'sim_state_parts'
USERS = 'sim_state_users'
TOKENS = 'sim_state_tokens'


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',', ':'))


def _rows(db, table, condition='', parameters=()):
    # All table names and WHERE clauses are fixed in this module.
    return dict(db.execute(f'SELECT k,v FROM {table} {condition}', parameters))


def _decoded(rows):
    return {key: json.loads(value) for key, value in rows.items()}


def _save_rows(db, table, original, current):
    removed = original.keys() - current.keys()
    if removed:
        db.executemany(f'DELETE FROM {table} WHERE k=?', ((key,) for key in removed))
    inserts = []
    updates = []
    for key, value in current.items():
        raw = encode(value)
        if key not in original:
            inserts.append((key, raw))
        elif original[key] != raw:
            updates.append((raw, key))
    # Never REPLACE an unseen row (particularly a token outside the scope of
    # this request). Unexpected key collisions roll back the entire change.
    if inserts:
        db.executemany(f'INSERT INTO {table}(k,v) VALUES(?,?)', inserts)
    if updates:
        db.executemany(f'UPDATE {table} SET v=? WHERE k=?', updates)


class LoadedState:
    def __init__(self, parts, users, tokens):
        self.parts, self.users, self.tokens = parts, users, tokens
        self.data = {}
        self.restore()

    def restore(self):
        """Rebuild a rejected mutation from the original rows in this transaction."""
        self.data.clear()
        self.data.update(_decoded(self.parts))
        self.data['users'] = _decoded(self.users)
        self.data['sessions'] = _decoded(self.tokens)

    def save(self, db):
        data = self.data
        business = {k: v for k, v in data.items() if k not in ('sessions', 'users')}
        _save_rows(db, PARTS, self.parts, business)
        _save_rows(db, USERS, self.users, data['users'])
        _save_rows(db, TOKENS, self.tokens, data['sessions'])


# These dispatch branches use only the authenticated user record.
OWNER_ONLY = frozenset(('get_customer_deposits', 'get_my_cards', 'get_customer_info',
                        'get_loan_list', 'get_installments_others', 'reconciliation_capabilities'))


# These operations need cross-owner lookup semantics (including the normal
# foreign-account rejection) but only selected business components.
READ_PARTS = {
    'get_categorized_transaction_report': ('ledger', EXTERNAL_DIRECTORY),
    'statement_page': (EXTERNAL_DIRECTORY,),
    'get_transaction_detail': ('transactions','ledger'),
    'get_transfer_transaction': ('transactions', EXTERNAL_DIRECTORY),
    'convert_card_number_to_iban': (EXTERNAL_DIRECTORY,),
    'get_transfer_deposit_and_card_list': (EXTERNAL_DIRECTORY,),
    'get_loan_detail': (), 'get_installments': (LOAN_STATE,), 'get_loan_owner_info': (),
}


# Reviewed dispatch branches. Cheque inquiries that mark a review, payment
# tokens and smart-transfer quotes deliberately retain the write transaction.
OWNER_SERVICE_READS = frozenset((
    'get_deactivation_agreements', 'get_facility_score_summary',
    'get_facility_score', 'get_facility_relation_types', 'get_mobile_transfer_agreements',
    'get_webview_wallet_darik_url', 'get_webview_omid_darik_url',
    'get_webview_omid_health_url', 'get_webview_samasoo_skill_advice_url',
    'get_webview_samasoo_job_advice_url', 'get_webview_samasoo_job_creation_facilities_url',
    'get_webview_samasoo_recruitment_and_employment_url', 'get_webview_samasoo_resume_maker_url',
    'get_webview_samasoo_education_url', 'get_webview_almas_url',
    'get_webview_opening_account_url', 'get_webview_merchant_url',
    'get_webview_baker_nanino_url', 'get_webview_hotel_url',
    'get_webview_neo_tour_url', 'get_webview_neo_parvaz_url',
    'get_webview_bimeh_url', 'get_webview_arbain_bimeh_url',
    'get_webview_buyer_nanino_url', 'get_webview_zar_investment_fund_url',
    'get_webview_ganjineh_investment_fund_url', 'get_webview_bazr_investment_fund_url',
    'get_webview_omid_krad_url',
))
OWNER_ONLY |= OWNER_SERVICE_READS

SERVICE_READ_PARTS = {
    **dict.fromkeys((
        'get_gift_card_agreements', 'get_gift_card_introduction', 'get_gift_card_design_availability',
        'get_gift_card_tags', 'get_gift_card_designs', 'get_gift_card_texts', 'get_gift_card_packages',
        'get_gift_card_package_detail', 'get_gift_card_charges', 'inquiry_gift_card_financial',
        'get_gift_card_user_information', 'get_gift_card_order_preview',
        'get_gift_cards', 'get_gift_card_detail', 'get_selected_cheque_recipients', 'inquiry_sayad_receiver_name',
    ), ('v21',)),
    'inquiry_gift_card_postal_code': ('v21', SHOWCASE_PROFILE),
    **dict.fromkeys(('get_cheque_menu', 'inquiry_cheque_book_list', 'inquiry_cheque'), ('v21', EXTERNAL_DIRECTORY)),
    **dict.fromkeys((
        'get_active_investment_funds', 'get_investment_fund_details', 'get_investment_profile',
        'get_investor_info', 'get_investment_appeals', 'get_investment_turnover', 'get_car_plates',
        'get_car_plate_detail',
    ), ('v22',)),
    'get_mobile_transfer': (EXTERNAL_DIRECTORY,),
}
READ_PARTS.update(SERVICE_READ_PARTS)
READ_PARTS['installment_document'] = (LOAN_STATE,)
READ_PARTS['lookup_operation'] = ('_sophia_operations_v1', 'transactions', 'pending', 'ledger')


# Scope preparatory bank calls to the partitions they actually inspect or
# mutate. Final debits and unknown operations keep the complete state path.
OWNER_CREDENTIAL_OPERATIONS = frozenset({
    'send_username_change_otp', 'send_password_change_otp', 'send_deactivation_otp',
    'verify_username_change_otp', 'verify_password_change_otp',
})

QUOTE_PARTS = ('transactions', 'pending', 'payments', 'references', EXTERNAL_DIRECTORY)
BUSINESS_PARTS = {
    'get_transfer_limits': QUOTE_PARTS,
    'quota_with_summary': tuple(key for key in QUOTE_PARTS if key != 'transactions'),
    'validate_smart_transfer': QUOTE_PARTS,
    'transfer_quote_with_summary': tuple(key for key in QUOTE_PARTS if key != 'transactions'),
    'get_withdraw_payment_token': ('payments', 'references'),
    'send_harim_otp': ('otps', EXTERNAL_DIRECTORY),
    'send_smart_harim_otp': ('otps', EXTERNAL_DIRECTORY),
    'transfer_to_other_step2': ('pending', 'otps'),
    **dict.fromkeys(OWNER_CREDENTIAL_OPERATIONS, ('otps', 'verified')),
}
BUSINESS_PARTS = {name: (DEMO_ALIASES,) + keys for name, keys in BUSINESS_PARTS.items()}


class QuotaBookings:
    """A read snapshot of booked debit totals, scoped to one customer's quota query."""

    def __init__(self, at, totals, incoming):
        self.at = at
        self.totals = totals
        self.incoming = incoming

    @classmethod
    def read(cls, db, owner, at, window, rail_kinds, *, include_incoming=False):
        month_start, month_end, day_start, day_end = window
        # Native SQLite walks the journal; only relevant rows reach Python.
        # A legacy explicit null timestamp meant 'now', whereas a missing key
        # meant epoch zero. The durable transaction rows are never rewritten.
        sql = """SELECT t.value FROM sim_state_parts AS p, json_each(p.v) AS t
                 WHERE p.k='transactions' AND
                       ((json_extract(t.value,'$.owner')=? AND
                         (COALESCE(json_extract(t.value,'$.timestamp'),0)>=?
                          OR json_type(t.value,'$.timestamp')='null'))"""
        args = (owner, month_start)
        if include_incoming:
            sql += """ OR (json_extract(t.value,'$.kind')='pol'
                           AND (json_extract(t.value,'$.timestamp')>=?
                                OR json_type(t.value,'$.timestamp')='null'))"""
            args += (day_start,)
        sql += ')'
        totals = {}
        incoming = {}
        for (raw,) in db.execute(sql, args):
            row = json.loads(raw)
            kind = row.get('kind')
            stamp = row.get('timestamp', 0)
            stamp = at if stamp is None else stamp
            is_today = day_start <= stamp < day_end
            if include_incoming and kind == 'pol' and is_today:
                target = row.get('destination')
                incoming[target] = incoming.get(target, 0) + 1
            if (include_incoming and row.get('owner') != owner
                    or kind not in rail_kinds or not month_start <= stamp < month_end):
                continue
            value = int(row.get('amount', 0)) + int(row.get('fee', 0))
            daily = value if is_today else 0
            keys = [(None, None, None), (kind, row.get('source'), None)]
            if include_incoming and kind == 'card' and row.get('sourceCard') is not None:
                keys.append((kind, row.get('source'), row['sourceCard']))
            for key in keys:
                pair = totals.get(key)
                if pair is None:
                    totals[key] = [daily, value]
                else:
                    pair[0] += daily
                    pair[1] += value
        return cls(at, totals, incoming)

    def used(self, kind, source, period, card_ref=None):
        daily, monthly = self.totals.get((kind, source, card_ref), (0, 0))
        return monthly if period == 'month' else daily


class StatementLedger:
    """Live, read-only projection held only while the statement snapshot is open."""

    def __init__(self, db):
        self.db = db

    def page(self, owner, query, offset, size):
        if offset > 2**63 - 1:
            return [], False
        filters = ["json_extract(entry.value,'$.owner')=?",
                   "json_extract(entry.value,'$.account')=?"]
        parameters = [owner, query['depositNumber']]
        for field, operator in (('fromDate', '>='), ('toDate', '<=')):
            if query[field]:
                filters.append("json_extract(entry.value,'$.timestamp')" + operator + "?")
                parameters.append(int(query[field]))
        if query['actionType'] is not None:
            filters.append("json_extract(entry.value,'$.credit')=?")
            parameters.append(int(query['actionType'] == 0))
        if query['payId']:
            filters.append("json_extract(entry.value,'$.payId')=?")
            parameters.append(query['payId'])
        if query['description']:
            filters.append("instr(json_extract(entry.value,'$.description'),?)>0")
            parameters.append(query['description'])
        # entry.key preserves original insertion order on timestamp/id ties.
        sql = ("SELECT entry.value FROM sim_state_parts AS part, json_each(part.v) AS entry "
               "WHERE part.k='ledger' AND " + " AND ".join(filters) +
               " ORDER BY json_extract(entry.value,'$.timestamp') DESC,"
               " json_extract(entry.value,'$.id') DESC, entry.key ASC LIMIT ? OFFSET ?")
        cursor = self.db.execute(sql, (*parameters, size + 1, offset))
        rows = [json.loads(raw) for (raw,) in islice(cursor, size)]
        return rows, cursor.fetchone() is not None


def load_business(db):
    return LoadedState(_rows(db, PARTS), _rows(db, USERS), {})


def load(db, operation=None, token_key=None, principal=None):
    if operation is None:
        return LoadedState(_rows(db, PARTS), _rows(db, USERS), _rows(db, TOKENS))
    if operation == 'get_token':
        return LoadedState({}, _rows(db, USERS, 'WHERE k=?', (principal,)), {})
    tokens = _rows(db, TOKENS, 'WHERE k=?', (token_key,))
    actor = json.loads(tokens[token_key]) if token_key in tokens else {}
    owner = actor.get('owner')
    if operation == 'login_um' or operation in OWNER_ONLY:
        if operation == 'login_um' and actor:
            tokens.update(_rows(db, TOKENS, "WHERE json_extract(v,'$.group')=?", (actor['group'],)))
        parts = _rows(db, PARTS, 'WHERE k=?', (DEMO_ALIASES,))
        return LoadedState(parts, _rows(db, USERS, 'WHERE k=?', (owner,)), tokens)

    # This inquiry is write-serialized and may add both a synthetic destination
    # and a reference. It does not need any other business state components.
    if operation == 'inquiry_destination_card' or operation in READ_PARTS:
        parts = _rows(db, PARTS, 'WHERE k=?', (DEMO_ALIASES,))
        keys = ('references', EXTERNAL_DIRECTORY) if operation == 'inquiry_destination_card' else READ_PARTS[operation]
        for key in keys:
            parts.update(_rows(db, PARTS, 'WHERE k=?', (key,)))
        return LoadedState(parts, _rows(db, USERS), tokens)
    keys = BUSINESS_PARTS.get(operation)
    if keys is None:
        parts = _rows(db, PARTS)
    else:
        placeholders = ','.join('?' for _ in keys)
        parts = _rows(db, PARTS, f'WHERE k IN ({placeholders})', keys)
    users = (_rows(db, USERS, 'WHERE k=?', (owner,))
             if operation in OWNER_CREDENTIAL_OPERATIONS else _rows(db, USERS))
    result = LoadedState(parts, users, tokens)
    if operation in {'verify_deactivation_otp', 'update_gift_card_order_preview'} and actor:
        # Deactivation invalidates all grants. Draft cleanup must see the other
        # active sessions of this owner or it will discard unrelated previews.
        extra = _rows(db, TOKENS, "WHERE json_extract(v,'$.owner')=?", (owner,))
        tokens.update(extra)
        result.data['sessions'].update(_decoded(extra))
    # Older reservations can refer to their owner only by token group. Preserve
    # the lookup used by transfer-limit decisions without loading all tokens.
    groups = {q['group'] for q in result.data.get('pending', {}).values()
              if isinstance(q, dict) and not q.get('owner') and q.get('group')}
    for group in groups:
        extra = _rows(db, TOKENS, "WHERE json_extract(v,'$.group')=? ORDER BY rowid LIMIT 1", (group,))
        tokens.update(extra)
        result.data['sessions'].update(_decoded(extra))
    return result


def install(db, state):
    """Called inside the existing BEGIN IMMEDIATE; DDL and data roll back together."""
    for table in (PARTS, USERS, TOKENS):
        db.execute(f'CREATE TABLE {table}(k TEXT PRIMARY KEY NOT NULL,v TEXT NOT NULL)')
    db.execute(f"CREATE INDEX sim_token_group ON {TOKENS}(json_extract(v,'$.group'))")
    db.execute(f"CREATE INDEX sim_token_owner ON {TOKENS}(json_extract(v,'$.owner'))")
    initial = LoadedState({}, {}, {})
    initial.data = state
    initial.save(db)
    db.execute('DROP TABLE state')
    db.execute(f"""CREATE VIEW state AS SELECT 1 AS id,
        json_set((SELECT json_group_object(k,json(v)) FROM {PARTS}),
          '$.users', json((SELECT json_group_object(k,json(v)) FROM {USERS})),
          '$.sessions', json((SELECT json_group_object(k,json(v)) FROM {TOKENS}))) AS data""")
    # json_each returns SQL 0/1 and NULL for JSON booleans/null. Preserve
    # those original types in a legacy whole-document maintenance UPDATE.
    part_value = """CASE type WHEN 'text' THEN json_quote(value) WHEN 'true' THEN 'true'
                    WHEN 'false' THEN 'false' WHEN 'null' THEN 'null' ELSE value END"""
    db.execute(f"""CREATE TRIGGER sim_state_legacy_update INSTEAD OF UPDATE ON state BEGIN
      SELECT CASE WHEN NEW.id IS NOT 1 OR json_type(NEW.data,'$.users') IS NOT 'object'
        OR json_type(NEW.data,'$.sessions') IS NOT 'object' THEN RAISE(ABORT,'invalid simulator state') END;
      DELETE FROM {PARTS};
      INSERT INTO {PARTS} SELECT key,{part_value} FROM json_each(NEW.data) WHERE key NOT IN ('users','sessions');
      DELETE FROM {USERS};
      INSERT INTO {USERS} SELECT key,value FROM json_each(NEW.data,'$.users');
      DELETE FROM {TOKENS};
      INSERT INTO {TOKENS} SELECT key,value FROM json_each(NEW.data,'$.sessions');
    END""")
