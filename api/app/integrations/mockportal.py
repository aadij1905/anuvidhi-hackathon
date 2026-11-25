"""MockPortal: pretends to be the GST portal / NIC e-way system. Never calls anything real.
IDs are derived from a hash of the payload so reruns are stable."""
import hashlib
import json
from datetime import datetime

from app.obs import event


def _h(*parts) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()


class MockPortal:
    def submit_return(self, gstin, ret_type, ret_period, payload):
        arn = f"AA{gstin[:2]}{ret_period[:2]}{ret_period[4:]}{int(_h(gstin, ret_type, payload)[:8], 16) % 10**7:07d}"
        event("mockportal_submit", ret_type=ret_type, ret_period=ret_period, arn=arn)
        return {"status": "FILED (MOCK)", "arn": arn, "ack_time": datetime.now().isoformat(timespec="seconds")}

    def push_ims_actions(self, gstin, actions):
        event("mockportal_ims", count=len(actions))
        return {"status": "SAVED (MOCK)", "accepted": sum(a["action"] == "ACCEPT" for a in actions),
                "pending": sum(a["action"] == "PENDING" for a in actions), "rejected": sum(a["action"] == "REJECT" for a in actions)}

    def generate_ewb(self, payload):
        ewb = str(100000000000 + int(_h(payload)[:10], 16) % 899999999999)
        event("mockportal_ewb", ewb=ewb)
        return {"ewb_no": ewb, "status": "GENERATED (MOCK)"}
