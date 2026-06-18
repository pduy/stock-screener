"""VIX regime classification and scoring."""

from app.models import VIXRegime
from app.services.yahoo import get_vix
from app.config import load_config


def classify_vix(vix_value: float) -> VIXRegime:
    """Classify VIX into regime and assign score based on config thresholds."""
    cfg = load_config()["vix"]

    if vix_value >= cfg["high"]:
        regime = "extreme"
        score = 30
    elif vix_value >= cfg["elevated"]:
        regime = "high"
        score = 25
    elif vix_value >= cfg["calm"]:
        regime = "elevated"
        score = 15
    else:
        regime = "calm"
        score = 5

    return VIXRegime(value=round(vix_value, 2), regime=regime, score=score)


def get_vix_regime() -> VIXRegime | None:
    """Fetch VIX and classify into regime."""
    vix_value = get_vix()
    if vix_value is None:
        return None
    return classify_vix(vix_value)