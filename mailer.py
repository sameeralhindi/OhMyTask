"""Email for OhMyTask: the manager's mail server settings (kept in dart_settings) and sending a short notification.
Standard library only (smtplib); works with Office 365, Gmail (app password) or the company's own mail server.
"""
import re, smtplib, ssl
from email.message import EmailMessage

KEYS = ("smtp_host", "smtp_port", "smtp_security", "smtp_user", "smtp_pass", "smtp_from", "mail_updates")
EMAIL = re.compile(r"^[^@\s,;<>\"']+@[^@\s,;<>\"']+\.[^@\s,;<>\"']+$")


def get(c):
    return {k: (c.execute("SELECT value FROM dart_settings WHERE key=?", (k,)).fetchone() or [""])[0] for k in KEYS}


def public(c):
    """The settings for the page: never the password itself."""
    s = get(c)
    s["has_password"] = bool(s.pop("smtp_pass"))
    s["ready"] = bool(s["smtp_host"] and s["smtp_from"])
    return s


def check_address(a):
    a = str(a or "").strip()
    if a and (len(a) > 200 or not EMAIL.match(a)):
        raise ValueError(f"'{a}' doesn't look like an email address")
    return a


def save(c, b):
    host = str(b.get("smtp_host") or "").strip()[:200]
    port = str(b.get("smtp_port") or "").strip()
    if port and not (port.isdigit() and 0 < int(port) < 65536):
        raise ValueError("the port is a number like 587 or 465")
    sec = b.get("smtp_security") if b.get("smtp_security") in ("starttls", "ssl", "none") else "starttls"
    f = dict(smtp_host=host, smtp_port=port, smtp_security=sec, smtp_user=str(b.get("smtp_user") or "").strip()[:200],
             smtp_from=check_address(b.get("smtp_from")), mail_updates="1" if b.get("mail_updates") else "0")
    if host and not f["smtp_from"]:
        raise ValueError("fill in the 'From' address the emails are sent from")
    if b.get("smtp_pass"):                              # an empty box keeps the saved password
        f["smtp_pass"] = str(b["smtp_pass"])[:500]
    if b.get("clear_pass"):
        f["smtp_pass"] = ""
    for k, v in f.items():
        c.execute("INSERT OR REPLACE INTO dart_settings VALUES(?,?)", (k, v))
    return public(c)


def send(c, to, subject, text):
    """Send one plain-text email. Raises ValueError with a message a manager can act on."""
    s = get(c)
    if not (s["smtp_host"] and s["smtp_from"]):
        raise ValueError("email isn't set up yet: Settings > Email notifications")
    to = check_address(to)
    if not to:
        raise ValueError("no email address")
    msg = EmailMessage()
    msg["From"], msg["To"] = s["smtp_from"], to
    msg["Subject"] = re.sub(r"[\r\n]+", " ", subject)[:200]
    msg.set_content(text)
    sec = s["smtp_security"] or "starttls"
    port = int(s["smtp_port"] or (465 if sec == "ssl" else 587 if sec == "starttls" else 25))
    try:
        ctx = ssl.create_default_context()
        srv = smtplib.SMTP_SSL(s["smtp_host"], port, timeout=20, context=ctx) if sec == "ssl" else smtplib.SMTP(s["smtp_host"], port, timeout=20)
        with srv:
            if sec == "starttls":
                srv.starttls(context=ctx)
            if s["smtp_user"]:
                srv.login(s["smtp_user"], s["smtp_pass"])
            srv.send_message(msg)
    except smtplib.SMTPAuthenticationError:
        raise ValueError("the mail server refused the user name or password (Gmail and Office 365 may need an app password)")
    except (smtplib.SMTPException, OSError, ssl.SSLError) as e:
        raise ValueError(f"couldn't reach the mail server: {e}")
