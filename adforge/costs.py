"""Cost and time ledger. Every provider call lands here, and the spend cap is enforced here."""

import json
from dataclasses import asdict, dataclass
from pathlib import Path


class SpendCapExceeded(RuntimeError):
    pass


@dataclass
class StageRun:
    stage: str
    provider: str
    model: str
    seconds: float
    cost_usd: float
    attempts: int
    scene: int | None = None


class Budget:
    """The spend cap. One Budget is shared by every run in a batch."""

    def __init__(self, cap_usd: float):
        self.cap_usd = cap_usd
        self.spent_usd = 0.0
        # Cost of calls that were started but have not reported yet. Counted
        # against the cap so parallel calls cannot overshoot it together.
        self._reserved = 0.0

    def reserve(self, estimate_usd: float) -> None:
        """Call before a paid request. Stops the run before the cap is crossed."""
        projected = self.spent_usd + self._reserved + estimate_usd
        if projected > self.cap_usd:
            raise SpendCapExceeded(
                f"next call (~${estimate_usd:.4f}) would bring spend to ${projected:.4f}, "
                f"cap is ${self.cap_usd:.2f}"
            )
        self._reserved += estimate_usd

    def release(self, estimate_usd: float) -> None:
        self._reserved = max(0.0, self._reserved - estimate_usd)


class Ledger:
    """Calls made by one run. Money is counted on the (possibly shared) Budget."""

    def __init__(self, budget: Budget | float):
        self.budget = budget if isinstance(budget, Budget) else Budget(budget)
        self.rows: list[StageRun] = []

    @property
    def total_usd(self) -> float:
        return sum(r.cost_usd for r in self.rows)

    def reserve(self, estimate_usd: float) -> None:
        self.budget.reserve(estimate_usd)

    def release(self, estimate_usd: float) -> None:
        self.budget.release(estimate_usd)

    def record(self, row: StageRun) -> None:
        self.rows.append(row)
        self.budget.spent_usd += row.cost_usd

    def by_stage(self) -> dict[str, dict[str, float]]:
        out: dict[str, dict[str, float]] = {}
        for r in self.rows:
            s = out.setdefault(r.stage, {"calls": 0, "seconds": 0.0, "cost_usd": 0.0, "retries": 0})
            s["calls"] += 1
            s["seconds"] = round(s["seconds"] + r.seconds, 3)
            s["cost_usd"] = round(s["cost_usd"] + r.cost_usd, 6)
            s["retries"] += r.attempts - 1
        return out

    def write(self, path: Path, extra: dict) -> None:
        report = {
            **extra,
            "total_cost_usd": round(self.total_usd, 6),
            "stages": self.by_stage(),
            "calls": [asdict(r) for r in self.rows],
        }
        path.write_text(json.dumps(report, indent=2))
