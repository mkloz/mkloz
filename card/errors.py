"""Exceptions shared by the card's modules."""


class CardError(Exception):
    """An expected failure, such as a bad setting or an unreachable API.

    The command-line tools report these as a one-line message and exit with
    status 1, instead of printing a traceback.
    """
