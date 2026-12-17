"""Sign-in beyond the password: Authenticator (TOTP) MFA, email sign-in codes and password reset.

Design rules
* A browser session is created in exactly one place (main.open_session) and only after every required factor.
* First factors are the password or a one-time email code. Both lead to an MFA challenge, never straight to a session.
* Email codes, TOTP secrets and recovery codes are never stored in plain text (HMAC digests / Fernet encryption).
* Endpoints that accept an email address answer identically for known and unknown accounts.
* Every guessable secret has both a per-secret failure cap and a per-email / per-IP throttle.
"""
import base64
import hashlib
import hmac
import logging
import os
import re
import secrets
import struct
import time
from datetime import datetime, timezone
from urllib.parse import quote

import segno
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from . import main as m
from .notifications import decrypt, encrypt, get_setting, send

router = APIRouter(prefix='/api')
log = logging.getLogger('tracker.auth')

ISSUER = os.environ.get('MFA_ISSUER', 'Bancapp Delivery Desk')
CODE_MINUTES = 10          # email sign-in / reset code lifetime
CHALLENGE_MINUTES = 10     # time allowed to finish the MFA step after the first factor
MAX_CODE_FAILURES = 5      # wrong guesses before an emailed code is burned
MAX_CHALLENGE_FAILURES = 5 # wrong MFA guesses before the challenge is burned
RESEND_SECONDS = 30
RECOVERY_COUNT = 10
RECOVERY_ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'  # no 0/O/1/I
CODE_ERROR = 'That code is invalid or has expired'


# ---------------------------------------------------------------- primitives
def _key():
    secret = os.environ.get('SETTINGS_ENCRYPTION_KEY', '')
    if not secret:
        raise HTTPException(500, 'SETTINGS_ENCRYPTION_KEY is required for MFA and email codes')
    return hashlib.sha256(b'bancapp-auth|' + secret.encode()).digest()


def digest(*parts):
    return hmac.new(_key(), '|'.join(str(p) for p in parts).encode(), hashlib.sha256).hexdigest()


def new_secret():
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip('=')


def totp(secret_b32, step, digits=6):
    """RFC 6238 / RFC 4226 with HMAC-SHA1, as used by Microsoft Authenticator."""
    key = base64.b32decode(secret_b32 + '=' * (-len(secret_b32) % 8))
    h = hmac.new(key, struct.pack('>Q', step), hashlib.sha1).digest()
    offset = h[-1] & 15
    return str((struct.unpack('>I', h[offset:offset + 4])[0] & 0x7FFFFFFF) % 10 ** digits).zfill(digits)


def check_totp(secret_b32, code, last_step=0, now=None, window=1):
    """Return the matched time step, or None. Steps at or before last_step are rejected (replay)."""
    code = re.sub(r'\D', '', code or '')
    if len(code) != 6:
        return None
    current = int((now if now is not None else time.time()) // 30)
    for step in range(current - window, current + window + 1):
        if step > last_step and hmac.compare_digest(totp(secret_b32, step), code):
            return step
    return None


def otpauth_uri(email, secret):
    label = quote(f'{ISSUER}:{email}', safe='')
    return f'otpauth://totp/{label}?secret={secret}&issuer={quote(ISSUER, safe="")}&algorithm=SHA1&digits=6&period=30'


def qr_data_uri(uri):
    return segno.make(uri, error='m').svg_data_uri(scale=5, border=2, dark='#2b1d4d', light='#ffffff')


def issue_recovery_codes(c, user_id):
    c.execute('DELETE FROM recovery_codes WHERE user_id=%s', (user_id,))
    codes = []
    for _ in range(RECOVERY_COUNT):
        raw = ''.join(secrets.choice(RECOVERY_ALPHABET) for _ in range(10))
        codes.append(raw[:5] + '-' + raw[5:])
        c.execute('INSERT INTO recovery_codes(user_id,code_hash) VALUES(%s,%s)', (user_id, digest('recovery', user_id, raw)))
    return codes


def use_recovery_code(c, user_id, code):
    raw = re.sub(r'[^A-Z0-9]', '', (code or '').upper())
    if len(raw) != 10:
        return False
    row = c.execute('UPDATE recovery_codes SET used_at=now() WHERE id=(SELECT id FROM recovery_codes WHERE user_id=%s AND code_hash=%s AND used_at IS NULL LIMIT 1) RETURNING id',
                    (user_id, digest('recovery', user_id, raw))).fetchone()
    return bool(row)


def recovery_remaining(c, user_id):
    return c.execute('SELECT count(*) AS n FROM recovery_codes WHERE user_id=%s AND used_at IS NULL', (user_id,)).fetchone()['n']


# ---------------------------------------------------------------- throttling
def ip_of(request):
    return request.client.host if request.client else 'unknown'


def blocked(c, kind, email, ip, per_email, per_ip):
    row = c.execute("SELECT count(*) FILTER (WHERE email=%s) AS e,count(*) FILTER (WHERE ip=%s) AS i FROM login_attempts WHERE kind=%s AND created_at>now()-interval '15 minutes'",
                    (email, ip, kind)).fetchone()
    return row['e'] >= per_email or row['i'] >= per_ip


def record(c, kind, email, ip):
    c.execute('INSERT INTO login_attempts(email,ip,kind) VALUES(%s,%s,%s)', (email[:254], ip, kind))


TOO_MANY = 'Too many attempts; try again in 15 minutes'


# ---------------------------------------------------------------- email
def dev_log_enabled():
    return os.environ.get('AUTH_DEV_LOG_CODES', '').lower() == 'true'


def deliver(to, subject, body, label='', code=''):
    """Runs after the HTTP response. Never raises and never logs mail bodies or provider errors.

    Direct send, not the notification outbox: the outbox batches, retries for minutes and copies managers,
    none of which is acceptable for a one-time code.
    """
    try:
        with m.db() as c:
            cfg = get_setting(c, 'mail')
        if cfg.get('enabled'):
            send(cfg, [to], [], subject.replace('\r', ' ').replace('\n', ' ')[:250], body)
            return
        if dev_log_enabled():
            log.warning('AUTH_DEV_LOG_CODES is on (development only) - %s for %s: %s', label, to, code)
            return
        log.warning('Authentication email not sent: the mail connection is not enabled')
    except Exception as exc:  # noqa: BLE001 - delivery must never break the request
        log.error('Authentication email failed (%s)', type(exc).__name__)


def signin_mail(name, code):
    return ('Your Bancapp Delivery Desk sign-in code',
            f'Hello {name},\n\nYour sign-in code is:\n\n    {code}\n\n'
            f'It expires in {CODE_MINUTES} minutes and works once. After entering it you will still be asked for your '
            'Microsoft Authenticator code.\n\nIf you did not request this, ignore this email. Never share the code with anyone.\n')


def reset_mail(name, code):
    return ('Reset your Bancapp Delivery Desk password',
            f'Hello {name},\n\nWe received a request to reset your Delivery Desk password. Your reset code is:\n\n    {code}\n\n'
            f'It expires in {CODE_MINUTES} minutes and works once. Enter it with a new password on the sign-in page. '
            'Signing in afterwards still needs your Authenticator code.\n\n'
            'If you did not request this, ignore this email; your password has not changed.\n')


def changed_mail(name):
    stamp = datetime.now(timezone.utc).strftime('%d %b %Y %H:%M UTC')
    return ('Your Bancapp Delivery Desk password was changed',
            f'Hello {name},\n\nYour Delivery Desk password was changed on {stamp} and all active sessions were signed out.\n\n'
            'If this was not you, contact your workspace administrator immediately.\n')


# ---------------------------------------------------------------- email codes
def consume_code(c, user_id, purpose, code):
    """True if the newest live code matches. Wrong guesses are counted and burn the code after MAX_CODE_FAILURES."""
    code = re.sub(r'\D', '', code or '')
    row = c.execute('SELECT * FROM auth_codes WHERE user_id=%s AND purpose=%s AND used_at IS NULL AND expires_at>now() ORDER BY id DESC LIMIT 1 FOR UPDATE',
                    (user_id, purpose)).fetchone()
    if not row:
        return False
    if len(code) == 6 and hmac.compare_digest(row['code_hash'], digest(purpose, user_id, code)):
        c.execute('UPDATE auth_codes SET used_at=now() WHERE id=%s', (row['id'],))
        return True
    failures = row['failures'] + 1
    c.execute('UPDATE auth_codes SET failures=%s,used_at=CASE WHEN %s>=%s THEN now() ELSE used_at END WHERE id=%s', (failures, failures, MAX_CODE_FAILURES, row['id']))
    return False


def request_code(purpose, email, request, tasks):
    email = m.normalize_work_email(email)
    ip = ip_of(request)
    with m.db() as c:
        # Counted by the address as typed, whether or not it exists, so the 429 never reveals an account.
        if blocked(c, 'code_request', email, ip, 5, 20):
            raise HTTPException(429, TOO_MANY)
        record(c, 'code_request', email, ip)
        user = c.execute('SELECT * FROM users WHERE email=%s AND active=true', (email,)).fetchone()
        if user:
            recent = c.execute("SELECT 1 FROM auth_codes WHERE user_id=%s AND purpose=%s AND created_at>now()-make_interval(secs=>%s)", (user['id'], purpose, RESEND_SECONDS)).fetchone()
            if not recent:
                code = f'{secrets.randbelow(10 ** 6):06d}'
                c.execute('UPDATE auth_codes SET used_at=now() WHERE user_id=%s AND purpose=%s AND used_at IS NULL', (user['id'], purpose))
                c.execute("INSERT INTO auth_codes(user_id,purpose,code_hash,expires_at) VALUES(%s,%s,%s,now()+make_interval(mins=>%s))",
                          (user['id'], purpose, digest(purpose, user['id'], code), CODE_MINUTES))
                subject, body = (signin_mail if purpose == 'login' else reset_mail)(user['name'], code)
                tasks.add_task(deliver, user['email'], subject, body, 'sign-in code' if purpose == 'login' else 'reset code', code)
    return {'ok': True, 'message': 'Verification code sent to your email' if purpose == 'login' else 'Password reset link sent to your email'}


# ---------------------------------------------------------------- shared flow
def after_first_factor(c, user, response, method):
    """Password or email code accepted. Start MFA, or finish immediately only if MFA is switched off."""
    if not m.MFA_REQUIRED:
        out = m.open_session(c, user, response)
        m.audit(c, user['email'], 'Signed in', changes={'method': method})
        return out
    purpose = 'verify' if user.get('mfa_secret') and user.get('mfa_enabled_at') else 'enroll'
    token = secrets.token_urlsafe(40)
    c.execute('DELETE FROM auth_challenges WHERE expires_at<now() OR user_id=%s', (user['id'],))
    c.execute("INSERT INTO auth_challenges(token_hash,user_id,purpose,method,expires_at) VALUES(%s,%s,%s,%s,now()+make_interval(mins=>%s))",
              (hashlib.sha256(token.encode()).hexdigest(), user['id'], purpose, method, CHALLENGE_MINUTES))
    return {'mfa': purpose, 'challenge': token, 'method': method, 'email': user['email']}


def load_challenge(c, token, purposes):
    row = c.execute('SELECT * FROM auth_challenges WHERE token_hash=%s AND expires_at>now() FOR UPDATE', (hashlib.sha256((token or '').encode()).hexdigest(),)).fetchone()
    if not row or row['purpose'] not in purposes:
        raise HTTPException(410, 'Your sign-in session expired. Please start again.')
    return row


# ---------------------------------------------------------------- request models
class EmailOnly(BaseModel):
    email: str = Field(max_length=254)


class EmailCode(BaseModel):
    email: str = Field(max_length=254)
    code: str = Field(max_length=32)


class ResetBody(BaseModel):
    email: str = Field(max_length=254)
    code: str = Field(max_length=32)
    new_password: str = Field(max_length=1024)


class ChallengeBody(BaseModel):
    challenge: str = Field(max_length=200)


class MfaBody(BaseModel):
    challenge: str = Field(max_length=200)
    code: str = Field(max_length=32)


class CodeOnly(BaseModel):
    code: str = Field(max_length=32)


# ---------------------------------------------------------------- endpoints
@router.get('/auth/options')
def options():
    with m.db() as c:
        available = bool(get_setting(c, 'mail').get('enabled')) or dev_log_enabled()
    return {'email_codes': available, 'password_reset': available, 'mfa_required': m.MFA_REQUIRED}


@router.post('/auth/email-code/request')
def email_code_request(body: EmailOnly, request: Request, tasks: BackgroundTasks):
    return request_code('login', body.email, request, tasks)


@router.post('/auth/email-code/verify')
def email_code_verify(body: EmailCode, request: Request, response: Response):
    email = m.normalize_work_email(body.email)
    ip = ip_of(request)
    with m.db() as c:
        if blocked(c, 'code_verify', email, ip, 10, 40):
            raise HTTPException(429, TOO_MANY)
        user = c.execute('SELECT * FROM users WHERE email=%s AND active=true', (email,)).fetchone()
        if not (user and consume_code(c, user['id'], 'login', body.code)):
            record(c, 'code_verify', email, ip)
            c.commit()
            raise HTTPException(400, CODE_ERROR)
        return after_first_factor(c, user, response, 'email code')


@router.post('/auth/password/forgot')
def password_forgot(body: EmailOnly, request: Request, tasks: BackgroundTasks):
    return request_code('reset', body.email, request, tasks)


@router.post('/auth/password/reset')
def password_reset(body: ResetBody, request: Request, tasks: BackgroundTasks):
    email = m.normalize_work_email(body.email)
    ip = ip_of(request)
    if len(body.new_password) < 12:
        raise HTTPException(422, 'Use at least 12 characters for the new password')
    if body.new_password.lower() == email:
        raise HTTPException(422, 'The password must not be your email address')
    with m.db() as c:
        if blocked(c, 'code_verify', email, ip, 10, 40):
            raise HTTPException(429, TOO_MANY)
        user = c.execute('SELECT * FROM users WHERE email=%s AND active=true FOR UPDATE', (email,)).fetchone()
        if not (user and consume_code(c, user['id'], 'reset', body.code)):
            record(c, 'code_verify', email, ip)
            c.commit()
            raise HTTPException(400, CODE_ERROR)
        c.execute('UPDATE users SET password_hash=%s,password_changed_at=now() WHERE id=%s', (m.hash_password(body.new_password), user['id']))
        c.execute('DELETE FROM sessions WHERE user_id=%s', (user['id'],))
        c.execute('DELETE FROM auth_challenges WHERE user_id=%s', (user['id'],))
        c.execute('UPDATE auth_codes SET used_at=now() WHERE user_id=%s AND used_at IS NULL', (user['id'],))
        m.audit(c, user['email'], 'Password reset')
        subject, text = changed_mail(user['name'])
        tasks.add_task(deliver, user['email'], subject, text, 'password changed notice')
    # Deliberately no session: signing in still needs the password and the Authenticator code.
    return {'ok': True, 'message': 'Password updated successfully'}


@router.post('/auth/mfa/enroll')
def mfa_enroll(body: ChallengeBody):
    with m.db() as c:
        challenge = load_challenge(c, body.challenge, {'enroll'})
        user = c.execute('SELECT * FROM users WHERE id=%s AND active=true', (challenge['user_id'],)).fetchone()
        if not user or user.get('mfa_enabled_at'):
            raise HTTPException(410, 'Your sign-in session expired. Please start again.')
        if challenge['pending_secret']:
            secret = decrypt(challenge['pending_secret'])
        else:
            secret = new_secret()
            c.execute('UPDATE auth_challenges SET pending_secret=%s WHERE token_hash=%s', (encrypt(secret), challenge['token_hash']))
        uri = otpauth_uri(user['email'], secret)
        return {'secret': secret, 'uri': uri, 'qr': qr_data_uri(uri)}


@router.post('/auth/mfa/verify')
def mfa_verify(body: MfaBody, request: Request, response: Response):
    ip = ip_of(request)
    with m.db() as c:
        challenge = load_challenge(c, body.challenge, {'verify', 'enroll'})
        user = c.execute('SELECT * FROM users WHERE id=%s AND active=true FOR UPDATE', (challenge['user_id'],)).fetchone()
        if not user:
            c.execute('DELETE FROM auth_challenges WHERE token_hash=%s', (challenge['token_hash'],))
            c.commit()
            raise HTTPException(410, 'Your sign-in session expired. Please start again.')
        email = user['email']
        if blocked(c, 'mfa', email, ip, 10, 40):
            raise HTTPException(429, TOO_MANY)
        ok, extra, how = False, {}, 'authenticator'
        if challenge['purpose'] == 'enroll':
            secret = decrypt(challenge['pending_secret']) if challenge['pending_secret'] else None
            step = check_totp(secret, body.code) if secret else None
            if step is not None and not user.get('mfa_enabled_at'):
                c.execute('UPDATE users SET mfa_secret=%s,mfa_enabled_at=now(),mfa_last_step=%s WHERE id=%s', (encrypt(secret), step, user['id']))
                extra['recovery_codes'] = issue_recovery_codes(c, user['id'])
                m.audit(c, email, 'MFA enrolled')
                ok = True
        else:
            step = check_totp(decrypt(user['mfa_secret']), body.code, user['mfa_last_step'])
            if step is not None:
                ok = bool(c.execute('UPDATE users SET mfa_last_step=%s WHERE id=%s AND mfa_last_step<%s RETURNING id', (step, user['id'], step)).fetchone())
            elif use_recovery_code(c, user['id'], body.code):
                ok, how = True, 'recovery code'
                extra['recovery_codes_remaining'] = recovery_remaining(c, user['id'])
        if not ok:
            record(c, 'mfa', email, ip)
            failures = challenge['failures'] + 1
            if failures >= MAX_CHALLENGE_FAILURES:
                c.execute('DELETE FROM auth_challenges WHERE token_hash=%s', (challenge['token_hash'],))
                c.commit()
                raise HTTPException(410, 'Too many incorrect codes. Please sign in again.')
            c.execute('UPDATE auth_challenges SET failures=%s WHERE token_hash=%s', (failures, challenge['token_hash']))
            c.commit()
            raise HTTPException(400, 'That code is incorrect or has expired. Check the code in your Authenticator app.')
        c.execute('DELETE FROM auth_challenges WHERE user_id=%s', (user['id'],))
        user = c.execute('SELECT * FROM users WHERE id=%s', (user['id'],)).fetchone()
        out = m.open_session(c, user, response)
        m.audit(c, email, 'Signed in', changes={'method': challenge['method'] + ' + ' + how})
        return {**out, **extra}


@router.post('/auth/recovery-codes')
def regenerate_recovery_codes(body: CodeOnly, request: Request, u=Depends(m.auth)):
    ip = ip_of(request)
    with m.db() as c:
        user = c.execute('SELECT * FROM users WHERE id=%s FOR UPDATE', (u['id'],)).fetchone()
        if not (user.get('mfa_secret') and user.get('mfa_enabled_at')):
            raise HTTPException(400, 'Authenticator is not set up for this account')
        if blocked(c, 'mfa', user['email'], ip, 10, 40):
            raise HTTPException(429, TOO_MANY)
        step = check_totp(decrypt(user['mfa_secret']), body.code, user['mfa_last_step'])
        if step is None or not c.execute('UPDATE users SET mfa_last_step=%s WHERE id=%s AND mfa_last_step<%s RETURNING id', (step, user['id'], step)).fetchone():
            record(c, 'mfa', user['email'], ip)
            c.commit()
            raise HTTPException(400, 'That code is incorrect or has expired. Check the code in your Authenticator app.')
        codes = issue_recovery_codes(c, user['id'])
        m.audit(c, user['email'], 'Recovery codes regenerated')
        return {'recovery_codes': codes}


@router.post('/users/{uid}/mfa/reset')
def reset_user_mfa(uid: int, u=Depends(m.auth)):
    """Lost phone: an administrator clears the enrolment; the person must enrol again at next sign-in."""
    m.require_action(u, 'manage_users')
    with m.db() as c:
        target = c.execute('SELECT * FROM users WHERE id=%s FOR UPDATE', (uid,)).fetchone()
        if not target:
            raise HTTPException(404, 'User not found')
        if target['role'] == 'super_admin' and u['role'] != 'super_admin':
            raise HTTPException(403, 'Super Admin accounts are protected')
        c.execute('UPDATE users SET mfa_secret=NULL,mfa_enabled_at=NULL,mfa_last_step=0 WHERE id=%s', (uid,))
        for table in ('recovery_codes', 'sessions', 'auth_challenges'):
            c.execute(f'DELETE FROM {table} WHERE user_id=%s', (uid,))
        m.audit(c, u['email'], 'MFA reset', changes={'email': target['email']})
    return {'ok': True}
