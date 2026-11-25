"""GSP adapter seam. Only MockPortal exists; a licensed GSP sandbox client would implement the same three methods."""
from typing import Protocol


class GSPAdapter(Protocol):
    def submit_return(self, gstin: str, ret_type: str, ret_period: str, payload: dict) -> dict: ...
    def push_ims_actions(self, gstin: str, actions: list[dict]) -> dict: ...
    def generate_ewb(self, payload: dict) -> dict: ...


def get_adapter() -> GSPAdapter:
    from .mockportal import MockPortal

    return MockPortal()
