class LedgerError(Exception):
    """The only domain exception; `code` is the machine-readable reason."""

    def __init__(
        self, code: str, message: str = "", data: dict | None = None, *, status: int | None = None
    ) -> None:
        self.code = code
        self.message = message
        # Structured detail for the client (042: which bank format to edit); sent as "data" in the
        # error body only when set.
        self.data = data
        # The HTTP status, where one code has two (070: a receipt over the limit is 413).
        self.status = status
        super().__init__(f"{code}: {message}" if message else code)
