# Quality-loop design

The project skill uses a maximum of five candidates:

1. deterministic baseline;
2. one control change;
3. one sampling change;
4. one prompt/model refinement;
5. reproduction of the best or one justified alternative.

Every candidate gets a structural report from `comfyui_quality_gate.py` and a visual review. Required
criteria are binary: the job completed, the file exists, dimensions and workflow are correct, and
the image meets identity/composition/edit-locality/safety requirements. A high score cannot override
a failed must-have. Stop early on the first candidate that passes all must-haves. After candidate 5,
return the best artifact, exact failures and the missing capability.

The coordinator can delegate model research, control research and visual critique to independent
agents. Agents return evidence or critique; the coordinator owns the shared ledger and final choice.
