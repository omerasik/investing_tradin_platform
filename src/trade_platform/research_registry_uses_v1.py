"""The uses of prices that the engines without a ledger record in the shared register (A-3), before they look at them.

``RESEARCH_ONLY``. ``research_registry_v1`` holds every use; the campaigns, the fixed-rule trials and the automatic search
record theirs through their own code. This module turns the declarations of the other engines into uses, so that none of
them can support a claim of independence without being written down first:

* forward tracking of one fixed rule (``forward_tracking_v1``) and of followed strategies (``auto_follow_v1``): ``TRACKED``
  for the days read so far, from the first day of the tracking;
* studies of the Strategy Lab on Bybit public-archive bars (``strategy_lab_study_v1``): a search, its freezing, its rerun
  and its walk-forward are all ``SEARCHED``, development and never validation;
* the investment trial on share prices (``investment_trial_v1``): ``EVALUATED`` once over its declared days, every company
  and the fund it is measured against;
* fetching prices (Binance Vision, the Bybit archive): ``ACQUIRED``, which is no research and never counts as a look.

Order and failure
-----------------
:func:`register_uses_v1` records the uses one by one, each in its own transaction, *before* the engine reads the prices.
Recording a use twice changes nothing, so a job that crashed and is started again records the same uses and goes on. A use
that is refused (reserved time, or an independent claim on time that is searched or unknown) stops the job before it reads
anything; the uses recorded before it stay, which counts a look that may not have happened, never the reverse. A use whose
identity is already recorded with another engine or dataset is kept as a conflict for a person and refused here.

What is not attested
--------------------
Nothing here marks time as unused. A period before the register knew every use stays ``UNKNOWN`` unless a person attests it;
the documented uses of the past (``DOCUMENTED_V1``) are lower bounds.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import UTC, date, datetime, time, timedelta
from typing import TYPE_CHECKING, Any, Final

from .research_registry_v1 import ResearchRegistryV1, StandingV1, UseV1

if TYPE_CHECKING:
    from .investment_trial_v1 import InvestmentTrialV1
    from .public_archive_research_bars_v1 import ResearchBarDatasetV1
    from .strategy_lab_study_v1 import StudySpecV1

USES_VERSION_V1: Final = "research-registry-uses-v1"
FORWARD_TRACKING_KIND_V1: Final = "forward-tracking-v1"
#: The name under which the documented past (``DOCUMENTED_V1``) knows the forward tracking; its declaration is in the note.
FORWARD_TRACKING_EXPERIMENT_V1: Final = "forward-tracking-v1:momentum-28-both"
STUDY_KIND_V1: Final = "strategy-lab-study"
INVESTMENT_KIND_V1: Final = "investment-trial-engine-v1"
_DAY: Final = timedelta(days=1)


def _midnight(day: date) -> datetime:
    return datetime.combine(day, time(), UTC)


def acquired_uses_v1(kind: str, source: str, instruments: Iterable[str], start: datetime, stop: datetime) -> list[UseV1]:
    """Fetching prices: recorded so that the register knows the files exist, never counted as a look."""
    return [UseV1(f"{kind}:{source}", kind, instrument, start, stop, "ACQUIRED", note="Prices fetched; no research.") for instrument in instruments]


def tracking_uses_v1(declaration: str, symbols: Sequence[str], first_day: date, through: date) -> list[UseV1]:
    """The days of the forward tracking read so far: ``[first_day, through]``."""
    if through < first_day:
        return []
    return [UseV1(FORWARD_TRACKING_EXPERIMENT_V1, FORWARD_TRACKING_KIND_V1, symbol, _midnight(first_day), _midnight(through + _DAY), "TRACKED",
                  dataset=None, note=f"declaration {declaration}") for symbol in symbols]


def followed_uses_v1(experiment: str, symbols: Sequence[str], start: datetime, stop: datetime) -> list[UseV1]:
    """One strategy of the automatic search followed forward (``auto_follow_v1``) over the days it has read."""
    return [UseV1(experiment, "auto-follow-v1", symbol, start, stop, "TRACKED", note="A strategy followed forward with virtual money.")
            for symbol in symbols]


def study_uses_v1(study: StudySpecV1, dataset: ResearchBarDatasetV1) -> list[UseV1]:
    """A Strategy Lab study on the bars of one Bybit perpetual: the whole bound window was learned from."""
    first = _midnight(date.fromisoformat(str(dataset.identity["first_utc_day"])))
    return [UseV1(study.content_hash, STUDY_KIND_V1, f"bybit-linear:{dataset.symbol}", first, dataset.last_bar_close_at, "SEARCHED",
                  dataset=dataset.content_hash, note=f"Strategy Lab study {study.label}: search, selection and walk-forward development.")]


def investment_trial_uses_v1(trial: InvestmentTrialV1, symbols: Iterable[str]) -> list[UseV1]:
    """The one look of a declared investment trial: every company and the fund, over its declared days."""
    return [UseV1(trial.identity, INVESTMENT_KIND_V1, f"us-equity:{symbol}", _midnight(trial.first), _midnight(trial.last + _DAY), "EVALUATED",
                  note="A declared investment trial, run once.") for symbol in sorted(set(symbols))]


def register_uses_v1(registry: ResearchRegistryV1, uses: Sequence[UseV1], *, now: datetime, independent: bool = False,
                     evaluations: int | None = None) -> list[StandingV1]:
    """Record every use before anything is read and return the standing each had; see "Order and failure"."""
    out = []
    for use in uses:  # a conflicting identity is kept for a person and refused by ``record`` itself
        out.append(registry.record(use, now=now, independent=independent))
        if evaluations is not None:
            registry.count(use, "declared", evaluations, now=now)
    return out


def standings_payload_v1(standings: Sequence[StandingV1]) -> list[dict[str, Any]]:
    return [{"instrument": item.instrument, "standing": item.standing, "ordinal": item.ordinal, "experiments": item.experiments} for item in standings]


__all__ = [
    "FORWARD_TRACKING_EXPERIMENT_V1",
    "FORWARD_TRACKING_KIND_V1",
    "INVESTMENT_KIND_V1",
    "STUDY_KIND_V1",
    "USES_VERSION_V1",
    "acquired_uses_v1",
    "followed_uses_v1",
    "investment_trial_uses_v1",
    "register_uses_v1",
    "standings_payload_v1",
    "study_uses_v1",
    "tracking_uses_v1",
]
