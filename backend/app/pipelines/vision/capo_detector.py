"""capo investigation. a missing capo class is reported; capo is never invented."""

from app.ai.interfaces import Detection
from app.pipelines.ir import CapoObservation

CAPO_CLASS_NAMES = frozenset({"capo"})
DEFAULT_CLASS_NAMES = ("dot", "finger", "fret", "fretboard")


def configured_class_names(class_names: list[str] | None) -> list[str]:
    if not class_names:
        return list(DEFAULT_CLASS_NAMES)
    return [name.strip() for name in class_names if name.strip()]


def inspect_capo(
    detections: list[Detection], class_names: list[str] | None = None
) -> CapoObservation:
    names = configured_class_names(class_names)
    capo_hits = [item for item in detections if item.class_name in CAPO_CLASS_NAMES]
    if not any(name in CAPO_CLASS_NAMES for name in names) and not capo_hits:
        return CapoObservation(
            available=False,
            detected=False,
            fret=None,
            confidence=None,
            reason=(
                "detector classes are "
                + ",".join(names)
                + "; no capo class is available, so capo is not inferred from frets or dots"
            ),
        )
    if not capo_hits:
        return CapoObservation(
            available=True,
            detected=False,
            fret=None,
            confidence=None,
            reason="capo class is configured, but no capo box was detected in this frame",
        )
    best = max(capo_hits, key=lambda item: item.confidence)
    return CapoObservation(
        available=True,
        detected=True,
        fret=None,
        confidence=best.confidence,
        bbox=best.bbox,
        reason="capo box detected; fret number still needs geometry and is not assumed",
    )
