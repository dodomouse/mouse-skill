def normalize_acquisition_state(value: str) -> str:
    """Return the normalized acquisition state for local search fixtures."""
    return value.strip().lower()
