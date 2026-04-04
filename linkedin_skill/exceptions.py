# linkedin_skill/exceptions.py


class AuthenticationError(Exception):
    """401 Unauthorized from LinkedIn API."""


class SkipProfile(Exception):
    """Profile must be skipped (404, private, blocked)."""


class ReachedConnectionLimit(Exception):
    """Weekly connection invite limit reached."""
