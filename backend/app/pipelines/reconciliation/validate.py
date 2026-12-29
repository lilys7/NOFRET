"""check that every arranged note is playable and matches its detected pitch."""

from app.music.fretboard import FretPosition, InvalidPositionError, sounding_pitch
from app.music.tab import TabArrangement
from app.music.tuning import Tuning
from app.pipelines.ir import SetupWindow, ValidationIssue, ValidationResult
from app.pipelines.setup import window_at


def validate_arrangement(
    arrangement: TabArrangement | None,
    windows: list[SetupWindow],
) -> ValidationResult:
    if arrangement is None:
        return ValidationResult(ok=True, issues=[])
    issues: list[ValidationIssue] = []
    for section in arrangement.sections:
        for measure in section.measures:
            window = window_at(windows, measure.start) if windows else None
            tuning = Tuning(
                (window.tuning_name if window else arrangement.tuning_name),
                tuple(window.tuning_open_midi if window else arrangement.tuning_open_midi),
            )
            capo = window.capo if window else arrangement.capo
            seen: set[tuple[float, int]] = set()
            for note in measure.notes:
                key = (note.start, note.string)
                if key in seen:
                    issues.append(
                        ValidationIssue(
                            description="two notes occupy the same string at the same time",
                            t=note.start,
                            string=note.string,
                            fret=note.fret,
                        )
                    )
                seen.add(key)
                try:
                    pitch = sounding_pitch(
                        tuning,
                        FretPosition(note.string, note.fret),
                        capo,
                    )
                except InvalidPositionError as exc:
                    issues.append(
                        ValidationIssue(
                            description=str(exc),
                            t=note.start,
                            string=note.string,
                            fret=note.fret,
                        )
                    )
                    continue
                if pitch != note.pitch_midi:
                    issues.append(
                        ValidationIssue(
                            description=(
                                f"string {note.string} fret {note.fret} sounds as midi {pitch}, "
                                f"but the detected pitch is {note.pitch_midi}"
                            ),
                            t=note.start,
                            string=note.string,
                            fret=note.fret,
                        )
                    )
    return ValidationResult(ok=not issues, issues=issues)
