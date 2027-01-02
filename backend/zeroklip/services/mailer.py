"""Sending documents by email over the company's SMTP server (TLS by default)."""
from __future__ import annotations

import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

from zeroklip.errors import Invalid
from zeroklip.models import Company
from zeroklip.sa.validators import email_problem


def send(company: Company, to: str, subject: str, body: str, attachments: list[tuple[str, bytes, str]]) -> None:
    if not company.smtp_host or not company.smtp_from:
        raise Invalid("Set up the outgoing mail server under Settings > Company > Email first")
    recipients = [a.strip() for a in to.replace(";", ",").split(",") if a.strip()]
    if not recipients or len(recipients) > 10:
        raise Invalid("Enter between one and ten email addresses")
    for address in recipients:
        problem = email_problem(address)
        if problem:
            raise Invalid(f"{address}: {problem}")
    if any(c in subject for c in "\r\n"):
        raise Invalid("The subject cannot contain line breaks")
    message = EmailMessage()
    message["From"] = formataddr((company.trading_name or company.legal_name, company.smtp_from))
    message["To"] = ", ".join(recipients)
    message["Subject"] = subject[:200]
    message["Message-ID"] = make_msgid(domain=company.smtp_from.split("@")[-1])
    message.set_content(body[:20000])
    for filename, data, mime in attachments:
        maintype, _, subtype = mime.partition("/")
        message.add_attachment(data, maintype=maintype, subtype=subtype, filename=filename)
    port = company.smtp_port or (465 if company.smtp_security == "ssl" else 587)
    context = ssl.create_default_context()
    try:
        if company.smtp_security == "ssl":
            client = smtplib.SMTP_SSL(company.smtp_host, port, timeout=20, context=context)
        else:
            client = smtplib.SMTP(company.smtp_host, port, timeout=20)
    except (smtplib.SMTPException, OSError) as exc:
        raise Invalid(f"The mail server could not be reached: {exc}") from None
    try:
        if company.smtp_security == "starttls":
            client.starttls(context=context)
        if company.smtp_username and company.smtp_password:
            client.login(company.smtp_username, company.smtp_password)
        client.send_message(message)
    except (smtplib.SMTPException, OSError) as exc:
        raise Invalid(f"The mail server refused the message: {exc}") from None
    finally:
        try:
            client.quit()
        except (smtplib.SMTPException, OSError):
            pass
