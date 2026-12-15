import uuid


class TokenConverter:
    """
    Matches the token of an invitation, with or without dashes.

    Django's own uuid converter only accepts dashes, but the links in the
    invitation emails have none.
    """
    regex = '[0-9a-fA-F]{32}|[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}'

    def to_python(self, value):
        return uuid.UUID(value)

    def to_url(self, value):
        return str(value)
