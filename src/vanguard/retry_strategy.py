"""Bound repeated diagnostics using observed failures and distinct hypotheses."""

import hashlib
import json


class RetryStrategy:
    hypotheses = ("implementation", "test-assumptions")
    instructions = {
        "implementation": "Trace the failing behavior through the implementation and test the smallest fix.",
        "test-assumptions": "Reproduce the failure independently and inspect test inputs and assumptions before changing code.",
    }

    def decide(self, checks, prior):
        failures = [{"index": i, "code": c["code"], "timeout": bool(c.get("timeout")),
                     "output": str(c.get("output") or "")[-1200:]}
                    for i, c in enumerate(checks) if c["code"] != 0 or c.get("timeout")]
        signature = hashlib.sha256(json.dumps(failures, sort_keys=True).encode()).hexdigest()
        used = {item.get("hypothesis") for item in prior if item.get("failure_sha256") == signature}
        hypothesis = next((name for name in self.hypotheses if name not in used), None)
        return {"retry": bool(failures and hypothesis), "hypothesis": hypothesis,
                "instruction": self.instructions.get(hypothesis),
                "failure_sha256": signature, "reason": "new_hypothesis" if hypothesis else "no_new_hypothesis"}
