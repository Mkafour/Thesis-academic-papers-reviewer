"""Expected business-rule failures raised by services; routes turn them into clear HTTP errors."""


class QuotaExceeded(Exception):
    """The user hit a daily limit."""


class NotReady(Exception):
    """The document is not in a state where this action makes sense."""
