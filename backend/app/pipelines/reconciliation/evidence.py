"""collect provenance for every source that entered reconciliation."""

from app.ai.interfaces import NoteEvent
from app.pipelines.ir import (
    ChordEstimate,
    EvidenceRef,
    Instruction,
    MissingEvidence,
    UserCorrection,
    VisionFrame,
)


def collect_evidence(
    *,
    instructions: list[Instruction],
    notes: list[NoteEvent],
    chords: list[ChordEstimate],
    frames: list[VisionFrame],
    corrections: list[UserCorrection],
    speech_ok: bool,
    audio_ok: bool,
) -> tuple[list[EvidenceRef], list[MissingEvidence]]:
    evidence: list[EvidenceRef] = []
    missing: list[MissingEvidence] = []
    if not speech_ok:
        missing.append(
            MissingEvidence(
                source="speech",
                reason="speech analysis did not succeed; tuning and capo fall back to defaults "
                "unless a user correction is present",
            )
        )
    if not audio_ok:
        missing.append(
            MissingEvidence(
                source="audio",
                reason="audio analysis did not succeed; no note candidates or arrangement",
            )
        )
    if not instructions and speech_ok:
        missing.append(
            MissingEvidence(
                source="speech",
                reason="no grounded tuning, capo, chord, or placement statements were extracted",
            )
        )
    for instruction in instructions:
        evidence.append(
            EvidenceRef(
                source=instruction.source,
                kind=instruction.type,
                ref=instruction.id,
                t=instruction.t_start,
                quote=instruction.evidence,
            )
        )
    for index, note in enumerate(notes):
        evidence.append(
            EvidenceRef(
                source="audio_detected",
                kind="note",
                ref=f"n{index}",
                t=note.start,
                score=note.amplitude,
            )
        )
    for index, chord in enumerate(chords):
        evidence.append(
            EvidenceRef(
                source="audio_detected",
                kind="chord",
                ref=f"c{index}:{chord.label}",
                t=chord.start,
                score=chord.score,
            )
        )
    for index, frame in enumerate(frames):
        evidence.append(
            EvidenceRef(
                source="vision_detected",
                kind="frame",
                ref=f"f{index}",
                t=frame.t,
                score=frame.geometry.geometry_confidence if frame.geometry else None,
            )
        )
    if not corrections:
        missing.append(
            MissingEvidence(
                source="user",
                reason="no user corrections are stored for this analysis",
            )
        )
    for correction in corrections:
        evidence.append(
            EvidenceRef(
                source="user_corrected",
                kind=correction.kind,
                ref=correction.id,
                t=correction.t_start,
                quote=correction.note,
            )
        )
    return evidence, missing
