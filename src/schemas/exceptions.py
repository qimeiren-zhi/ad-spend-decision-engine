"""Shared domain exceptions for adapters, engine, and API layers."""


class Tier3SheetForbiddenError(ValueError):
    """Raised when attempting to read a forbidden Tier 3 prototype sheet."""


class FxCalibrationError(ValueError):
    """Raised when FX calibration fails with no valid previous-month or user fallback rate."""


class InvalidDecisionDateError(ValueError):
    """Raised when decision_date leaves zero remaining days in the month (H = T - tau < 1) or is otherwise invalid."""
