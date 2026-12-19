"""Basic checks that an email address can plausibly receive mail."""
DISPOSABLE = {
    "mailinator.com", "10minutemail.com", "guerrillamail.com", "yopmail.com", "tempmail.com",
    "temp-mail.org", "trashmail.com", "sharklasers.com", "getnada.com", "maildrop.cc",
    "throwawaymail.com", "dispostable.com", "fakeinbox.com", "mailnesia.com",
}


def domain_can_receive_mail(domain):
    """False only when DNS says the domain cannot receive email. Network trouble never blocks anyone."""
    try:
        import dns.exception
        import dns.resolver
    except ImportError:
        return True
    try:
        answers = dns.resolver.resolve(domain, "MX", lifetime=4)
        return any(str(r.exchange).rstrip(".") for r in answers)
    except dns.resolver.NXDOMAIN:
        return False
    except dns.resolver.NoAnswer:
        try:
            dns.resolver.resolve(domain, "A", lifetime=4)
            return True
        except (dns.resolver.NoAnswer, dns.resolver.NXDOMAIN):
            return False
        except dns.exception.DNSException:
            return True
    except dns.exception.DNSException:
        return True


def check_email(email, check_dns=True):
    domain = email.rsplit("@", 1)[-1].lower()
    if domain in DISPOSABLE:
        return "Temporary email addresses are not allowed. Use your real email."
    if check_dns and not domain_can_receive_mail(domain):
        return "We could not find a mail server for that email domain. Check the spelling."
    return None
