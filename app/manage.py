"""Operator recovery tools. Run on the server with shell access; nothing here is reachable over HTTP.

    python -m app.manage list-users
    python -m app.manage reset-password admin@bancapp.in
    python -m app.manage reset-mfa admin@bancapp.in
    python -m app.manage unlock admin@bancapp.in

With Docker:  docker compose exec app python -m app.manage reset-password admin@bancapp.in

Use these when the only administrator is locked out: the email reset flow needs working mail, and mail is
configured by an administrator, so it cannot rescue the very first one.
"""
import argparse
import getpass
import sys

from . import main as m  # noqa: E402 - main must load first (routers import it back)


def find(c, email):
    user = c.execute('SELECT * FROM users WHERE email=%s', (email.strip().lower(),)).fetchone()
    if not user:
        raise SystemExit(f'No account with email {email}. Run list-users to see the registered emails.')
    return user


def list_users(_):
    with m.db() as c:
        rows = c.execute('SELECT email,role,active,mfa_enabled_at,last_login_at FROM users ORDER BY id').fetchall()
    print(f'{"email":38} {"role":18} {"active":7} {"MFA":5} last sign-in')
    for r in rows:
        print(f'{r["email"]:38} {r["role"]:18} {str(r["active"]):7} {"yes" if r["mfa_enabled_at"] else "no":5} {r["last_login_at"] or "never"}')


def reset_password(args):
    password = getpass.getpass('New password (12+ characters): ')
    if len(password) < 12:
        raise SystemExit('Use at least 12 characters.')
    if password != getpass.getpass('Repeat new password: '):
        raise SystemExit('The two entries differ; nothing was changed.')
    with m.db() as c:
        user = find(c, args.email)
        c.execute('UPDATE users SET password_hash=%s,password_changed_at=now(),active=true WHERE id=%s', (m.hash_password(password), user['id']))
        for table in ('sessions', 'auth_challenges', 'auth_codes'):
            c.execute(f'DELETE FROM {table} WHERE user_id=%s', (user['id'],))
        c.execute('DELETE FROM login_attempts WHERE email=%s', (user['email'],))
        m.audit(c, 'System', 'Password reset from command line', changes={'email': user['email']})
    print(f'Password updated for {user["email"]}; all sessions were signed out. Sign-in still needs the Authenticator code.')


def reset_mfa(args):
    with m.db() as c:
        user = find(c, args.email)
        c.execute('UPDATE users SET mfa_secret=NULL,mfa_enabled_at=NULL,mfa_last_step=0 WHERE id=%s', (user['id'],))
        for table in ('recovery_codes', 'sessions', 'auth_challenges'):
            c.execute(f'DELETE FROM {table} WHERE user_id=%s', (user['id'],))
        m.audit(c, 'System', 'MFA reset from command line', changes={'email': user['email']})
    print(f'Authenticator cleared for {user["email"]}. They will be asked to enrol a new one at next sign-in.')


def unlock(args):
    with m.db() as c:
        user = find(c, args.email)
        n = c.execute('DELETE FROM login_attempts WHERE email=%s', (user['email'],)).rowcount
    print(f'Cleared {n} recorded failed attempt(s) for {user["email"]}. Attempts counted per IP address expire on their own after 15 minutes.')


def main(argv=None):
    parser = argparse.ArgumentParser(prog='python -m app.manage', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('list-users').set_defaults(run=list_users)
    for name, fn in (('reset-password', reset_password), ('reset-mfa', reset_mfa), ('unlock', unlock)):
        p = sub.add_parser(name)
        p.add_argument('email')
        p.set_defaults(run=fn)
    args = parser.parse_args(argv)
    args.run(args)


if __name__ == '__main__':
    sys.exit(main())
