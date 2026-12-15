"""Structured console logging and run_log stage tracking."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any


@dataclass(frozen=True)
class StageMetric:
    """Row-count record for one pipeline stage."""

    run_id: str
    as_of_date: date
    stage_name: str
    rows_in: int
    rows_out: int
    rows_rejected: int
    started_at: datetime
    status: str = "SUCCESS"


def get_logger(name: str = "crm_etl") -> logging.Logger:
    """Return a clean console logger without duplicate handlers."""
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler()
        formatter = logging.Formatter("%(levelname)s | %(message)s")
        handler.setFormatter(formatter)
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
    return logger


class RunTracker:
    """Collects stage row counts during a pipeline execution."""

    def __init__(self, run_id: str, as_of_date: date, logger: logging.Logger | None = None) -> None:
        self.run_id = run_id
        self.as_of_date = as_of_date
        self.logger = logger or get_logger()
        self.metrics: list[StageMetric] = []

    def log_stage(
        self,
        stage_name: str,
        rows_in: int,
        rows_out: int,
        rows_rejected: int = 0,
        status: str = "SUCCESS",
    ) -> StageMetric:
        """Record stage counts and emit a structured console log line.

        Note: started_at uses wall clock strictly for operational audit logging
        and never influences any pipeline output.
        """
        metric = StageMetric(
            run_id=self.run_id,
            as_of_date=self.as_of_date,
            stage_name=stage_name,
            rows_in=rows_in,
            rows_out=rows_out,
            rows_rejected=rows_rejected,
            started_at=datetime.now(timezone.utc).replace(tzinfo=None),
            status=status,
        )
        self.metrics.append(metric)
        self.logger.info(
            "stage=%s in=%d out=%d rejected=%d status=%s",
            stage_name,
            rows_in,
            rows_out,
            rows_rejected,
            status,
        )
        return metric

    def to_records(self) -> list[dict[str, Any]]:
        """Convert collected StageMetric entries into row dicts for DuckDB."""
        return [
            {
                "run_id": m.run_id,
                "as_of_date": m.as_of_date,
                "stage_name": m.stage_name,
                "rows_in": m.rows_in,
                "rows_out": m.rows_out,
                "rows_rejected": m.rows_rejected,
                "started_at": m.started_at,
                "status": m.status,
            }
            for m in self.metrics
        ]
