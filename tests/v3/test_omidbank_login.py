"""Browser session lifetime against a synthetic simulator and a shared in-memory repository."""
import json
from uuid import uuid4

import pytest

from app.v3.infrastructure.omidbank.client import Client
from app.v3.infrastructure.settings import V3Settings
from app.v3.application.conversations.service import COOKIE
from test_m02_conversations import ENV, app_for, client, create
from test_m03_agent import agent_repo


@pytest.fixture
def demo_app(monkeypatch, agent_repo):
    users = [
        dict(username='first', password='synthetic-only', display_name='کاربر اول',
             national_code='0000000011', mobile_number='09000000012'),
        dict(username='second', password='synthetic-only', display_name='<em>کاربر دوم</em>',
             national_code='0000000021', mobile_number='09000000022'),
    ]
    logins = []

    async def call(self, name, payload):
        if name == 'get_customer_info':
            return {'nationalCode': self.identity['national_code']}
        assert name in ('get_token', 'login_um')
        if name == 'login_um':
            logins.append(self.identity['username'])
        return {'accessToken': 'synthetic'}

    async def revoke(token):
        agent_repo.identities.pop(token, None)

    async def issue(customer_id, expires_at, previous):
        await revoke(previous)
        token = uuid4().hex + uuid4().hex
        agent_repo.identities[token] = dict(customer_id=customer_id, expires_at=expires_at)
        return token

    monkeypatch.setattr(Client, 'call', call)
    agent_repo.issue_bank_identity = issue
    agent_repo.resolve_bank_identity = agent_repo.resolve_identity
    agent_repo.revoke_bank_identity = revoke
    env = {
        **ENV, 'NIUSHA_V3_AGENT_ENABLED': 'true', 'NIUSHA_V3_MOCK_BANKING_ENABLED': 'true',
        'NIUSHA_V3_BANKING_PROVIDER': 'omidbank', 'NIUSHA_V3_INTELLIGENCE_PROVIDER': 'mock',
        'NIUSHA_V3_OMIDBANK_API_KEY': 'synthetic', 'NIUSHA_V3_DEFAULT_DEMO_USER': 'first',
        'NIUSHA_V3_OMIDBANK_DEMO_USERS': json.dumps(users),
    }
    agent_repo.settings = V3Settings.from_environment(env)
    return app_for(monkeypatch, env=env), logins


def test_session_survives_refresh_but_not_a_new_lifespan(demo_app):
    app, logins = demo_app
    with client(app) as c:
        state = c.get('/api/v3/demo-session')
        assert state.json()['active'] is None and not logins and not c.cookies
        assert state.headers['cache-control'] == 'no-store'
        for private in ('0000000011', '09000000012', 'synthetic-only', 'password'):
            assert private not in state.text
        assert c.get('/api/v3/conversations').status_code == 401
        assert c.get('/api/v3/demo-users').status_code == 401
        assert c.post('/api/v3/demo-login', json={'username': 'unknown'}).status_code == 404
        assert c.post('/api/v3/demo-login', json={'username': 'first', 'owner': 'x'}).status_code == 422
        response = c.post('/api/v3/demo-login', json={'username': 'first'})
        assert 'HttpOnly' in response.headers['set-cookie']
        token = c.cookies.get(COOKIE)
        chat = create(c)
        assert c.get('/api/v3/demo-session').json()['active'] == 'first'
        assert c.post('/api/v3/demo-session', json={}).json()['new_identity'] is False
        assert logins == ['first']
    with client(app) as c:
        c.cookies.set(COOKIE, token, path='/api/v3')
        assert c.get('/api/v3/demo-session').json()['active'] is None
        assert c.get('/api/v3/conversations').status_code == 401
        assert c.post('/api/v3/demo-users/switch', json={'username': 'second'}).status_code == 401
        c.cookies.clear()
        assert c.post('/api/v3/demo-login', json={'username': 'first'}).status_code == 200
        assert c.get('/api/v3/conversations').json()['items'][0]['conversation_id'] == chat['conversation_id']
        assert c.post('/api/v3/demo-users/switch', json={'username': 'second'}).status_code == 200
        assert not c.get('/api/v3/conversations').json()['items']
        token = c.cookies.get(COOKIE)
        assert c.post('/api/v3/demo-logout', json={}).status_code == 200
        assert not c.cookies
        c.cookies.set(COOKIE, token, path='/api/v3')
        assert c.get('/api/v3/conversations').status_code == 401
        assert logins == ['first', 'first', 'second']
