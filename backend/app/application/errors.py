from app.domain.contract_types import JsonDetails


class ContractError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        retryable: bool = False,
        details: JsonDetails | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable
        self.details = details if details is not None else {}
