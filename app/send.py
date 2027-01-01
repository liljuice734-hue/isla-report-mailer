"""The two ways out: a folder for testing, and a mail server. Each says clearly if trying again is safe."""
import smtplib, ssl
from email.message import EmailMessage
from pathlib import Path


class Temporary(Exception): "Nothing was sent. It is safe to try again."
class Refused(Exception): "It will never work like this."
class Unclear(Exception): "It may have been sent. Trying again could send it twice."


class Folder:
    """Sends nothing. Each message becomes a file that a mail program can open."""
    def __init__(self, path: Path): self.path = path
    def __call__(self, m: EmailMessage) -> None: self.path.mkdir(parents=True, exist_ok=True); (self.path / f"{m['Message-ID'].strip('<>').split('@')[0]}.eml").write_bytes(m.as_bytes())


class Smtp:
    def __init__(self, host: str, port: int, user: str, password: str, security: str = "starttls", patience: float = 30): self.__dict__.update(host=host, port=port, user=user, password=password, security=security, patience=patience)
    def __call__(self, m: EmailMessage) -> None:
        s = None
        try:
            try:
                s = smtplib.SMTP_SSL(self.host, self.port, timeout=self.patience, context=ssl.create_default_context()) if self.security == "tls" else smtplib.SMTP(self.host, self.port, timeout=self.patience)
                if self.security == "starttls": s.starttls(context=ssl.create_default_context())
                s.ehlo_or_helo_if_needed()
                if self.user: s.login(self.user, self.password)
            except smtplib.SMTPAuthenticationError: raise Temporary("The mail server did not accept the sign-in")
            except (OSError, smtplib.SMTPException) as x: raise Temporary(f"The mail server can't be reached ({type(x).__name__})")
            try: s.send_message(m)
            except smtplib.SMTPRecipientsRefused as x: code = next(iter(x.recipients.values()))[0]; raise (Temporary if 400 <= code < 500 else Refused)(f"The mail server refused the address ({code})")
            except smtplib.SMTPResponseException as x: raise (Temporary if 400 <= x.smtp_code < 500 else Refused)(f"The mail server refused the message ({x.smtp_code})")
            except (OSError, smtplib.SMTPServerDisconnected): raise Unclear("The connection broke while sending")
            except (smtplib.SMTPException, ValueError) as x: raise Refused(f"The mail server can't take this message ({type(x).__name__})")
        finally:
            if s:
                try: s.close()
                except OSError: pass
