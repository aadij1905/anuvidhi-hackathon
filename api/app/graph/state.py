import operator
from typing import Annotated, TypedDict


class State(TypedDict, total=False):
    business_id: int
    job: str | None  # RECON | RETURNS | EWAY for period/back-office jobs
    period: str
    inbound: dict  # normalised inbound message
    media: dict  # {uri, type}
    intent: str
    extracted_invoice: dict  # canonical invoice dict being worked on
    invoice_id: int
    field_confidence: dict
    issues: list
    pending_approval: dict  # {approval_id, action_type, question...}
    decision: dict  # resume value {approval_id, decision, choice}
    recon_results: list
    return_drafts: dict
    eway: dict
    outbound_messages: Annotated[list, operator.add]  # message_log ids sent by this thread
    history: Annotated[list, operator.add]  # node path, for the graph trace panel
