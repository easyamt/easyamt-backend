from app.domain.errors import PersistenceUnavailable


def test_existing_email_check_accepts_no_password(api_client, monkeypatch):
    seen = []
    def lookup(email):
        seen.append(email)
        return True
    monkeypatch.setattr(api_client.app.state.database, "email_exists", lookup)
    response = api_client.post('/v1/auth/registration-check', json={'email': ' Existing@example.org '})
    assert response.status_code == 200
    assert response.json() == {'exists': True}
    assert response.headers['cache-control'] == 'no-store'
    assert seen == ['Existing@example.org']
    assert api_client.post('/v1/auth/registration-check', json={'email': 'a@example.org', 'password': 'secret'}).status_code == 422


def test_registration_absent_and_unavailable(api_client, monkeypatch):
    monkeypatch.setattr(api_client.app.state.database, 'email_exists', lambda email: False)
    assert api_client.post('/v1/auth/registration-check', json={'email': 'new@example.org'}).json() == {'exists': False}
    def unavailable(email):
        raise PersistenceUnavailable
    monkeypatch.setattr(api_client.app.state.database, 'email_exists', unavailable)
    assert api_client.post('/v1/auth/registration-check', json={'email': 'new@example.org'}).status_code == 503


def test_registration_checks_are_rate_limited(api_client, monkeypatch):
    monkeypatch.setattr(api_client.app.state.database, 'email_exists', lambda email: False)
    for _ in range(10):
        assert api_client.post('/v1/auth/registration-check', json={'email': 'new@example.org'}).status_code == 200
    response = api_client.post('/v1/auth/registration-check', json={'email': 'new@example.org'})
    assert response.status_code == 429
    assert response.headers['retry-after'] == '60'
