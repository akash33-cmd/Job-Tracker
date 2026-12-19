"""Outgoing email through an HTTPS API (Resend) or classic SMTP.

HTTPS works on every host, including ones that block SMTP ports (Render's free plan does).
Delivery results are plain strings so routes never see provider details or credentials.
"""
import base64
import smtplib
from email.message import EmailMessage

import requests

RESEND_URL = "https://api.resend.com/emails"
TIMEOUT = 8  # seconds per network step, so a dead mail server cannot hold a worker for long


def configured(cfg):
    return bool(cfg.get("RESEND_API_KEY") or cfg.get("SMTP_HOST"))


def _from(cfg, fallback=""):
    return cfg.get("EMAIL_FROM") or cfg.get("SMTP_FROM") or cfg.get("SMTP_USER") or fallback


def _send_resend(cfg, to, subject, text, reply_to=None, attachment=None):
    payload = {"from": _from(cfg), "to": [to], "subject": subject, "text": text}
    if reply_to:
        payload["reply_to"] = reply_to
    if attachment:
        name, data = attachment
        payload["attachments"] = [{"filename": name, "content": base64.b64encode(data).decode()}]
    try:
        reply = requests.post(RESEND_URL, json=payload, timeout=TIMEOUT,
                              headers={"Authorization": "Bearer " + cfg["RESEND_API_KEY"]})
        return reply.status_code < 300
    except requests.RequestException:
        return False


def _send_smtp(cfg, to, subject, text, reply_to=None, attachment=None):
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = subject, _from(cfg, to), to
    if reply_to:
        msg["Reply-To"] = reply_to
    msg.set_content(text)
    if attachment:
        msg.add_attachment(attachment[1], maintype="application", subtype="pdf", filename=attachment[0])
    try:
        with smtplib.SMTP(cfg["SMTP_HOST"], int(cfg.get("SMTP_PORT") or 587), timeout=TIMEOUT) as server:
            server.starttls()
            if cfg.get("SMTP_USER"):
                server.login(cfg["SMTP_USER"], cfg.get("SMTP_PASSWORD") or "")
            server.send_message(msg)
        return True
    except (smtplib.SMTPException, OSError):
        return False


def _deliver(cfg, to, subject, text, reply_to=None, attachment=None):
    send = _send_resend if cfg.get("RESEND_API_KEY") else _send_smtp
    return send(cfg, to, subject, text, reply_to, attachment)


def send_code(cfg, to_email, code):
    """Email a verification code. Returns email, console (nothing configured, development only) or failed."""
    if not configured(cfg):
        print(f"[JobTracker] Email is not set up. Verification code for {to_email}: {code}", flush=True)
        return "console"
    text = (f"Your JobTracker verification code is {code}.\nIt expires in 10 minutes. "
            "If you did not create an account, ignore this email.")
    return "email" if _deliver(cfg, to_email, "Your JobTracker verification code", text) else "failed"


def send_application(cfg, job, applicant_email, details, resume_bytes, resume_name):
    """Email an application to the company inbox. Returns sent, not_configured or failed."""
    inbox = cfg.get("APPLICATIONS_INBOX")
    if not (inbox and configured(cfg)):
        return "not_configured"
    text = (f"New application for {job.title} at {job.company} ({job.location})\n\n"
            f"Name: {details['full_name']}\nEmail: {applicant_email}\nPhone: {details['phone']}\n\n"
            f"Cover note:\n{details['cover_letter'] or '(none)'}\n\nResume attached.\n")
    subject = f"Application for {job.title}: {details['full_name']}"
    ok = _deliver(cfg, inbox, subject, text, reply_to=applicant_email, attachment=(resume_name, resume_bytes))
    return "sent" if ok else "failed"
