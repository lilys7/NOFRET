"""turn vision frames into evidence only when the observation is complete enough.

phase 7 geometry leaves string numbers and absolute frets unset, and suitable_for_tab is
false. those frames stay missing or uncertain evidence. they do not choose frets.
"""

from app.music.fingering import PositionEvidence
from app.music.fretboard import FretPosition
from app.pipelines.ir import Conflict, EvidenceRef, MissingEvidence, SetupWindow, VisionFrame
from app.pipelines.setup import window_at

VISION_HOLD_SECONDS = 0.6


def vision_inputs(
    frames: list[VisionFrame],
    windows: list[SetupWindow],
) -> tuple[list[PositionEvidence], list[MissingEvidence], list[Conflict], bool]:
    missing: list[MissingEvidence] = []
    conflicts: list[Conflict] = []
    evidence: list[PositionEvidence] = []
    if not frames:
        missing.append(
            MissingEvidence(
                source="vision",
                reason="no vision frames were stored; ranking uses speech, audio, and theory only",
            )
        )
        return evidence, missing, conflicts, False

    usable = False
    uncertain_frames = 0
    for frame in frames:
        window = window_at(windows, frame.t) if windows else None
        capo = window.capo if window is not None else 0
        if frame.capo.available and frame.capo.detected and frame.capo.fret is not None:
            if window is not None and frame.capo.fret != window.capo:
                conflicts.append(
                    Conflict(
                        kind="vision_capo",
                        description=(
                            f"vision reports capo {frame.capo.fret} at {frame.t:.1f}s; "
                            f"spoken setup is capo {window.capo}. the spoken timeline stays "
                            "in effect"
                        ),
                        t=frame.t,
                        evidence=[
                            EvidenceRef(
                                source="vision_detected",
                                kind="capo",
                                ref=f"{frame.t:.3f}",
                                t=frame.t,
                                score=frame.capo.confidence,
                            ),
                            EvidenceRef(
                                source="transcript_explicit",
                                kind="setup_window",
                                ref=f"{window.start:.3f}",
                                t=window.start,
                                quote="; ".join(window.evidence) or None,
                            ),
                        ],
                    )
                )
        elif not frame.capo.available:
            missing.append(
                MissingEvidence(
                    source="vision_capo",
                    reason=frame.capo.reason,
                    t=frame.t,
                )
            )

        frame_used = False
        if frame.suitable_for_tab:
            for finger in frame.fingers:
                if finger.string_number is None or finger.absolute_fret is None:
                    continue
                relative = finger.absolute_fret - capo
                if relative < 0:
                    continue
                evidence.append(
                    PositionEvidence(
                        start=frame.t,
                        end=frame.t + VISION_HOLD_SECONDS,
                        position=FretPosition(finger.string_number, relative),
                        weight=0.4,
                        source="vision_detected",
                    )
                )
                frame_used = True
                usable = True
        if not frame_used:
            uncertain_frames += 1

    if uncertain_frames:
        missing.append(
            MissingEvidence(
                source="vision",
                reason=(
                    f"{uncertain_frames} vision frame(s) lack a usable string number and "
                    "absolute fret, or are marked unsuitable for tab; they were kept and "
                    "not used to choose frets"
                ),
            )
        )
    if not any(frame.capo.available for frame in frames):
        # one summary is enough; per-frame capo reasons are repetitive
        missing = [item for item in missing if item.source != "vision_capo"]
        missing.append(
            MissingEvidence(
                source="vision_capo",
                reason=frames[0].capo.reason,
            )
        )
    return evidence, missing, conflicts, usable
