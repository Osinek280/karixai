class UserError(Exception):
    """A problem explained to the user in the panel, in their own language."""

    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


class NotFound(UserError):
    def __init__(self, message: str = "Nie znaleziono. Odśwież stronę."):
        super().__init__(message, 404)
