"""reconcile pipeline observations into a versioned result.

speech sets the tuning and capo timeline. audio supplies notes. vision is kept as evidence
and used for ranking only when a frame is marked suitable and has a string and fret.
user corrections overlay setup or placement without deleting the original observations.
"""

from app.ai.interfaces import NoteEvent
from app.music.fingering import PositionEvidence
from app.music.fretboard import FretPosition
from app.music.tab import TabArrangement
from app.pipelines import reconcile as reconcile_helpers
from app.pipelines.ir import (
    IR_SCHEMA_VERSION,
    RECONCILIATION_SCHEMA_VERSION,
    AnalysisIR,
    ChordEstimate,
    Conflict,
    Instruction,
    MissingEvidence,
    NoteDecision,
    RankedPosition,
    ReconciliationResult,
    UserCorrection,
    VisionFrame,
)
from app.pipelines.reconciliation.confidence import arrangement_confidence, note_confidence
from app.pipelines.reconciliation.corrections import apply_setup_corrections
from app.pipelines.reconciliation.evidence import collect_evidence
from app.pipelines.reconciliation.ranking import rank_notes
from app.pipelines.reconciliation.validate import validate_arrangement
from app.pipelines.reconciliation.vision import vision_inputs
from app.pipelines.setup import build_setup_timeline, summarize_setup

USER_PLACEMENT_WEIGHT = 2.0


def _correction_evidence(corrections: list[UserCorrection]) -> list[PositionEvidence]:
    evidence: list[PositionEvidence] = []
    for item in corrections:
        if item.kind != "note_position" or item.string is None or item.fret is None:
            continue
        evidence.append(
            PositionEvidence(
                start=item.t_start,
                end=item.t_end,
                position=FretPosition(item.string, item.fret),
                weight=USER_PLACEMENT_WEIGHT,
                source="user_corrected",
            )
        )
    return evidence


def _chosen_candidate(
    decision_candidates: list[RankedPosition], string: int | None, fret: int | None
) -> RankedPosition | None:
    if string is None or fret is None:
        return None
    for candidate in decision_candidates:
        if candidate.string == string and candidate.fret == fret:
            return candidate
    return None


def reconcile(
    *,
    instructions: list[Instruction],
    notes: list[NoteEvent],
    chords: list[ChordEstimate],
    frames: list[VisionFrame],
    corrections: list[UserCorrection] | None = None,
    beat_times: list[float] | None = None,
    tempo_bpm: float | None = None,
    duration: float,
    speech_spans: list[tuple[float, float]] | None = None,
    speech_ok: bool = True,
    audio_ok: bool = True,
    vision_status: str = "skipped",
) -> ReconciliationResult:
    corrections = corrections or []
    speech_spans = speech_spans or []
    beat_times = beat_times or []
    evidence, missing = collect_evidence(
        instructions=instructions,
        notes=notes,
        chords=chords,
        frames=frames,
        corrections=corrections,
        speech_ok=speech_ok,
        audio_ok=audio_ok,
    )
    windows, conflicts = build_setup_timeline(instructions, duration)
    windows, correction_conflicts = apply_setup_corrections(windows, corrections, duration)
    conflicts = [*conflicts, *correction_conflicts]
    tuning, tuning_obj, capo = summarize_setup(windows, instructions)
    if tuning.status == "assumed_default":
        missing.append(
            MissingEvidence(
                source="speech",
                reason="no tuning was stated; standard tuning is assumed",
            )
        )
    if capo.status == "not_stated" and not any(item.kind == "capo" for item in corrections):
        missing.append(
            MissingEvidence(
                source="speech",
                reason="no capo was mentioned; frets are computed without a capo",
            )
        )

    vision_evidence, vision_missing, vision_conflicts, vision_used = vision_inputs(frames, windows)
    missing.extend(vision_missing)
    conflicts.extend(vision_conflicts)
    if vision_status not in {"succeeded", "skipped"}:
        missing.append(
            MissingEvidence(
                source="vision",
                reason=f"vision pipeline {vision_status}; ranking continues without vision",
            )
        )

    extra_evidence = [*_correction_evidence(corrections), *vision_evidence]
    placement = [*reconcile_helpers.placement_evidence(instructions), *extra_evidence]
    warnings = ["confidence values are uncalibrated model scores"]
    arrangement = None
    decisions: list[NoteDecision] = []
    if audio_ok and notes:
        if windows:
            conflicts.extend(reconcile_helpers.audio_range_conflicts_for_timeline(notes, windows))
        conflicts.extend(
            reconcile_helpers.chord_conflicts(instructions, chords, capo.fret, windows=windows)
        )
        arrangement = reconcile_helpers.build_tab(
            notes=notes,
            instructions=instructions,
            tuning=tuning_obj,
            capo=capo.fret,
            beat_times=beat_times,
            tempo_bpm=tempo_bpm,
            duration=duration,
            audio_chords=chords,
            speech_spans=speech_spans,
            warnings=warnings,
            windows=windows,
            extra_evidence=extra_evidence,
        )
        assigned = {
            (round(note.start, 4), note.pitch_midi): note
            for section in arrangement.sections
            for measure in section.measures
            for note in measure.notes
        }
        for note, _window, candidates in rank_notes(notes, windows, placement):
            tab_note = assigned.get((round(note.start, 4), note.pitch_midi))
            chosen_string = tab_note.string if tab_note else None
            chosen_fret = tab_note.fret if tab_note else None
            chosen = _chosen_candidate(candidates, chosen_string, chosen_fret)
            confidence, margin, reasons = note_confidence(note.amplitude, candidates, chosen)
            if tab_note is None:
                reasons.append("note was omitted because it was unplayable or dropped")
            decisions.append(
                NoteDecision(
                    start=note.start,
                    end=note.end,
                    pitch_midi=note.pitch_midi,
                    amplitude=note.amplitude,
                    chosen_string=chosen_string,
                    chosen_fret=chosen_fret,
                    candidates=candidates,
                    margin=margin,
                    confidence=confidence,
                    needs_review=bool(reasons) or tab_note is None,
                    review_reasons=reasons,
                    evidence=[
                        *(chosen.evidence if chosen else []),
                    ],
                )
            )
        _mark_arrangement_reviews(arrangement, decisions, conflicts, speech_spans)
    elif audio_ok:
        warnings.append("audio analysis succeeded but stored no notes")
        missing.append(MissingEvidence(source="audio", reason="no note events were stored"))
    else:
        warnings.append("no arrangement generated: audio analysis did not succeed")

    validation = validate_arrangement(arrangement, windows)
    review_reasons: list[str] = []
    if conflicts:
        review_reasons.append("contradictory evidence was kept and needs review")
    if any(item.needs_review for item in decisions):
        review_reasons.append("one or more notes have low confidence or close candidate scores")
    if not validation.ok:
        review_reasons.append("the arrangement failed playability validation")
    if vision_status == "succeeded" and not vision_used:
        review_reasons.append("vision observations were stored but not used to choose frets")
    if missing:
        review_reasons.append("some evidence is missing; defaults or remaining sources were used")

    confidence = arrangement_confidence(decisions)
    return ReconciliationResult(
        schema_version=RECONCILIATION_SCHEMA_VERSION,
        ir_schema_version=IR_SCHEMA_VERSION,
        evidence=evidence,
        missing_evidence=_dedupe_missing(missing),
        conflicts=conflicts,
        notes=decisions,
        confidence=confidence,
        confidence_calibrated=False,
        needs_review=bool(review_reasons) or not validation.ok,
        review_reasons=review_reasons,
        validation=validation,
        arrangement=arrangement,
        user_correction_ids=[item.id for item in corrections],
        vision_used_for_ranking=vision_used,
        warnings=warnings,
    )


def reconcile_ir(
    ir: AnalysisIR,
    duration: float | None = None,
    corrections: list[UserCorrection] | None = None,
) -> ReconciliationResult:
    speech_ok = ir.pipelines["speech"].status == "succeeded"
    audio_ok = ir.pipelines["audio"].status == "succeeded"
    vision_status = ir.pipelines["vision"].status
    span = duration if duration is not None else ir.media.duration
    speech_spans = (
        [(segment.start, segment.end) for segment in ir.transcript.segments]
        if ir.transcript
        else []
    )
    corrections = corrections or []
    result = reconcile(
        instructions=ir.instructions,
        notes=ir.notes,
        chords=ir.chords,
        frames=ir.vision_frames,
        corrections=corrections,
        beat_times=ir.beat_times,
        tempo_bpm=ir.tempo_bpm,
        duration=span,
        speech_spans=speech_spans,
        speech_ok=speech_ok,
        audio_ok=audio_ok,
        vision_status=vision_status,
    )
    windows, _conflicts = build_setup_timeline(ir.instructions, span)
    windows, _overlay = apply_setup_corrections(windows, corrections, span)
    ir.setup_windows = windows
    ir.tuning, _tuning, ir.capo = summarize_setup(windows, ir.instructions)
    ir.conflicts = list(result.conflicts)
    ir.arrangement = result.arrangement
    ir.reconciliation = result
    ir.warnings.extend(item for item in result.warnings if item not in ir.warnings)
    return result


def _mark_arrangement_reviews(
    arrangement: TabArrangement,
    decisions: list[NoteDecision],
    conflicts: list[Conflict],
    speech_spans: list[tuple[float, float]],
) -> None:
    review_times = {round(item.start, 3) for item in decisions if item.needs_review}
    conflict_times = [item.t for item in conflicts if item.t is not None]
    for section in arrangement.sections:
        for measure in section.measures:
            reasons = list(measure.review_reasons)
            if any(measure.start <= t < measure.end for t in review_times):
                reasons.append("a note in this measure is low confidence or ambiguous")
            if any(t is not None and measure.start <= t < measure.end for t in conflict_times):
                reasons.append("this measure overlaps contradictory evidence")
            overlaps_speech = any(
                start < measure.end and end > measure.start for start, end in speech_spans
            )
            if (
                measure.notes
                and overlaps_speech
                and "instructor speech overlaps this measure" not in reasons
            ):
                reasons.append("instructor speech overlaps this measure")
            measure.review_reasons = reasons
            measure.needs_review = bool(reasons)


def _dedupe_missing(items: list[MissingEvidence]) -> list[MissingEvidence]:
    seen: set[tuple[str, str]] = set()
    out: list[MissingEvidence] = []
    for item in items:
        key = (item.source, item.reason)
        if key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out
