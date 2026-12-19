"""Visual redaction policy — faces / license plates must be obscured before a
frame or result leaves the device.

The policy itself only *declares* the requirement: evaluation returns a
MODIFY result carrying the redaction settings, and output paths call
:func:`governance.redaction.apply_redaction` to do the pixel work. See
:mod:`governance.redaction` for the configuration keys.
"""

from __future__ import annotations

from governance.context import GovernanceContext
from governance.models import GovernanceResult, PolicyDecision, PolicyDomain
from governance.policies.base import GovernancePolicy
from governance.redaction import RedactionConfig


class VisualRedactionPolicy(GovernancePolicy):
    name = "visual_redaction"
    version = "1.0"
    domain = PolicyDomain.UNIVERSAL
    description = (
        "Blur faces and license plates (and chosen labels) in frames and "
        "results before they leave the device."
    )

    def _setup(self, params: dict) -> None:
        # Validate eagerly so a bad YAML fails at load time.
        self.redaction = RedactionConfig.from_dict(params)

    def evaluate(self, context: GovernanceContext) -> list[GovernanceResult]:
        return [
            GovernanceResult(
                policy_name=self.config.name,
                decision=PolicyDecision.MODIFY,
                reason="Frames must be redacted ("
                + ", ".join(self.redaction.targets + self.redaction.labels)
                + ") before leaving the device",
                severity=self.config.severity,
                modifications={"redact_visual": dict(self.redaction.__dict__)},
            )
        ]
