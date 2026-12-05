class LedgerError(Exception):
    """The only domain exception; `code` is the machine-readable reason."""

    def __init__(self, code: str, message: str = "", data: dict | None = None) -> None:
        self.code = code
        self.message = message
        # Structured detail for the client (042: which bank format to edit); sent as "data" in the
        # error body only when set.
        self.data = data
        super().__init__(f"{code}: {message}" if message else code)
