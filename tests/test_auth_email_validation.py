import pytest
from fastapi.testclient import TestClient

from app import main


VALID_EMAILS = [
    'dhananjay.pratap@bancapp.in',
    'dhananjay@bancapp.in',
    'firstname.lastname@bancapp.in',
]
INVALID_EMAILS = [
    'dhananjay@gmail.com',
    'dhananjay@yahoo.com',
    'dhananjay@bancapp.com',
    'dhananjay@bancapp.in.example.com',
    'dhananjay.bancapp.in',
    'dhananjay@othercompany.com',
    '.dhananjay@bancapp.in',
    'dhananjay..pratap@bancapp.in',
]
ERROR = 'Please enter a valid BancApp work email address ending with @bancapp.in.'
client = TestClient(main.app)


@pytest.mark.parametrize('email', VALID_EMAILS)
def test_normalizes_valid_bancapp_emails(email):
    assert main.normalize_work_email('  ' + email.upper() + '  ') == email.lower()


@pytest.mark.parametrize('email', INVALID_EMAILS)
def test_rejects_invalid_bancapp_emails(email):
    with pytest.raises(main.HTTPException) as error:
        main.normalize_work_email(email)
    assert error.value.status_code == 422
    assert error.value.detail == ERROR


@pytest.mark.parametrize(
    ('path', 'payload'),
    [
        ('/api/login', {'email': 'dhananjay@gmail.com', 'password': 'secret'}),
        ('/api/auth/email-code/request', {'email': 'dhananjay@gmail.com'}),
        ('/api/auth/email-code/verify', {'email': 'dhananjay@gmail.com', 'code': '123456'}),
        ('/api/auth/password/forgot', {'email': 'dhananjay@gmail.com'}),
        ('/api/auth/password/reset', {
            'email': 'dhananjay@gmail.com',
            'code': '123456',
            'new_password': 'A-long-test-password-123!',
        }),
    ],
)
def test_auth_endpoints_reject_non_company_domains_before_database_access(path, payload):
    response = client.post(path, json=payload)
    assert response.status_code == 422
    assert response.json()['detail'] == ERROR
