"""One daily summary for the next Berlin calendar day's registration deadlines."""
import argparse
import json
import smtplib
import ssl
import sys
from datetime import datetime, timedelta, date
from email.message import EmailMessage
from email.utils import formatdate
from zoneinfo import ZoneInfo
from sqlalchemy import text
from main import engine, ELIGIBLE, mail_recipient

BERLIN = ZoneInfo('Europe/Berlin')


def pending(conn, deadline):
    stmt = text(f"""
        SELECT t.id, t.name, t.place, t.dates, u.first, u.last,
               r.age, r.discipline, r.partner
        FROM registrations r
        JOIN tournaments t ON t.id=r.tournament_id
        JOIN users u ON u.id=r.user_id
        WHERE r.status='Möchte spielen' AND t.deadline=:deadline AND ({ELIGIBLE})
        ORDER BY t.start_date, t.name, t.id, u.last, u.first, r.age, r.discipline
    """)
    return list(conn.execute(stmt, {'deadline': deadline}).mappings())


def message(rows, deadline, sender, recipient, final=False):
    day = deadline.strftime('%d.%m.%Y')
    mail = EmailMessage()
    mail['From'] = sender
    mail['To'] = recipient
    mail['Subject'] = f'Turnierportal | Offene Meldungen ({len(rows)}) | Meldeschluss {day}'
    mail['Date'] = formatdate(localtime=True)
    suffix = '-final' if final else ''
    if final:
        mail.replace_header('Subject', 'Letzte Erinnerung | ' + mail['Subject'])
    mail['Message-ID'] = f'<tbe-meldungen-{deadline.isoformat()}{suffix}@{sender.split("@")[-1]}>'
    when = 'Heute' if final else 'Morgen'
    lines = [f'{when}, am {day}, endet die Meldefrist für folgende Teilnahmewünsche.']
    previous = None
    for r in rows:
        if previous != r['id']:
            lines.extend(['', r['name'], f"{r['dates']} · {r['place'] or 'Ort offen'}"])
            previous = r['id']
        line = f"• {r['first']} {r['last']} · {r['age']} {r['discipline']}"
        if r['discipline'] in ('Mixed', 'Doppel'):
            line += ' mit ' + r['partner'] if r['partner'] else ' · Partner offen'
        lines.append(' '.join(line.split()))
    lines.extend(['', 'Bitte nach der Meldung den Status im Turnierportal auf „Gemeldet“ setzen.',
                  'https://89.144.42.250/'])
    mail.set_content('\n'.join(lines))
    return mail


def send(mail, credentials):
    client = smtplib.SMTP_SSL('smtp.gmail.com', 465, timeout=30, context=ssl.create_default_context())
    try:
        client.login(credentials['sender'], credentials['password'])
        client.send_message(mail)
    finally:
        client.close()


def run(conn, today, recipient, deliver=None, final=False):
    deadline = today if final else today + timedelta(days=1)
    if deliver:
        conn.execute(text('SELECT pg_advisory_xact_lock(74362907)'))
        key = ('deadline_final_' if final else 'deadline_sent_') + deadline.isoformat()
        if conn.execute(text('SELECT 1 FROM settings WHERE key=:key'), {'key': key}).first():
            return 'already sent'
    rows = pending(conn, deadline)
    if rows and deliver:
        deliver(rows, deadline, recipient)
        conn.execute(text('INSERT INTO settings (key,value) VALUES (:key,:value)'),
                     {'key': key, 'value': str(len(rows))})
    return f'deadline={deadline} pending={len(rows)} sent={bool(rows and deliver)}'


def deliver_gmail(rows, deadline, recipient, final=False):
    credentials = json.load(sys.stdin)
    send(message(rows, deadline, credentials['sender'], recipient, final), credentials)


def send_manual(mode, recipient, credentials):
    if mode == 'test':
        mail = EmailMessage()
        mail['From'] = credentials['sender']
        mail['To'] = recipient
        mail['Subject'] = 'Turnierportal | Testmail'
        mail['Date'] = formatdate(localtime=True)
        mail.set_content('Das ist eine Testmail des TB Eltville Turnierportals. '
                         'Der automatische Versand der Meldelisten bleibt unverändert.')
        send(mail, credentials)
        return 'Gmail hat die Testmail angenommen. Bitte prüfe auch den Spam-Ordner.'

    if mode != 'reminder':
        raise ValueError('Unbekannter Mailtyp')
    today = datetime.now(BERLIN).date()
    deadline = (today + timedelta(days=1)).strftime('%d.%m.%Y')
    def deliver(rows, day, address):
        send(message(rows, day, credentials['sender'], address), credentials)
    with engine.begin() as conn:
        result = run(conn, today, recipient, deliver)
    if result == 'already sent':
        return f'Die Sammelmail für den Meldeschluss am {deadline} wurde bereits versendet.'
    if result.endswith('sent=False'):
        return f'Keine offenen Wünsche mit Meldeschluss am {deadline}. Keine E-Mail versendet.'
    return f'Gmail hat die Sammelmail für den Meldeschluss am {deadline} angenommen.'


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--send-to')
    mode.add_argument('--preview-date', type=date.fromisoformat)
    args = parser.parse_args()
    now = datetime.now(BERLIN)
    today = args.preview_date or now.date()
    final = bool(args.send_to and now.hour >= 22)
    try:
        with engine.begin() as conn:
            recipient = mail_recipient(conn, args.send_to) if args.send_to else None
            def deliver(rows, day, address):
                deliver_gmail(rows, day, address, final)
            result = run(conn, today, recipient, deliver if args.send_to else None, final)
        print(result)
    except Exception as exc:
        print(f'Mail job failed: {type(exc).__name__}', file=sys.stderr)
        sys.exit(1)
