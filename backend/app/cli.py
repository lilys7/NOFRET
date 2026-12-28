"""command line entry point: `nofret doctor`, `nofret models pull`, `nofret analyze FILE`."""

import argparse
import logging
import shutil
import sys
from pathlib import Path

from app.ai import registry
from app.ai.errors import ProviderError
from app.core.config import Settings, get_settings
from app.music.tab import render_ascii
from app.pipelines.run import AnalysisInputError, analyze_media


def _doctor(settings: Settings) -> int:
    """report which local components are ready. makes no paid api calls."""
    ok = True

    def line(name: str, status: bool, detail: str) -> None:
        nonlocal ok
        ok = ok and status
        print(f"[{'ok' if status else '!!'}] {name}: {detail}")

    for tool in ("ffmpeg", "ffprobe"):
        path = shutil.which(tool)
        line(tool, bool(path), path or "not found (brew install ffmpeg)")

    print(f"speech provider: {settings.speech_provider}")
    if settings.speech_provider == "faster_whisper":
        from app.ai.providers.faster_whisper_transcriber import FasterWhisperTranscriber

        t = FasterWhisperTranscriber(
            settings.whisper_model,
            device=settings.whisper_device,
            compute_type=settings.whisper_compute_type,
            download_root=settings.whisper_download_root,
            allow_download=False,
        )
        try:
            t.load()
            line("whisper model", True, f"{settings.whisper_model} is available locally")
        except ProviderError as exc:
            line("whisper model", False, exc.message)
    else:
        line("speech", bool(settings.openai_api_key), "openai selected (paid, optional)")

    print(f"llm provider: {settings.llm_provider}")
    try:
        llm = registry.get_llm(settings)
        line("llm", True, f"{llm.name}/{llm.model} ready" if llm else "disabled")
    except ProviderError as exc:
        line("llm", False, exc.message)

    try:
        notes = registry.get_note_transcriber(settings)
        notes.load()  # type: ignore[attr-defined]
        line("basic pitch", True, notes.model)
    except ProviderError as exc:
        line("basic pitch", False, exc.message)

    print(f"vision provider: {settings.vision_provider}")
    try:
        detector = registry.get_detector(settings)
        line("vision", True, detector.model if detector else "disabled")
    except ProviderError as exc:
        line("vision", False, f"{exc.message} (vision is optional; analysis continues without it)")
    print(
        "roboflow key: "
        + (
            "set (only used if VISION_PROVIDER=roboflow)"
            if settings.roboflow_api_key
            else "not set (not required)"
        )
    )

    print(
        "openai key: "
        + (
            "set (only used if a provider is set to openai)"
            if settings.openai_api_key
            else "not set (not required)"
        )
    )
    return 0 if ok else 1


def _pull(settings: Settings) -> int:
    from app.ai.providers.faster_whisper_transcriber import FasterWhisperTranscriber

    print(f"downloading faster-whisper model '{settings.whisper_model}' ...")
    FasterWhisperTranscriber(
        settings.whisper_model,
        device=settings.whisper_device,
        compute_type=settings.whisper_compute_type,
        download_root=settings.whisper_download_root,
        allow_download=True,
    ).load()
    print("done. pull the llm separately with: ollama pull " + settings.ollama_model)
    return 0


def _analyze(settings: Settings, args: argparse.Namespace) -> int:
    try:
        ir = analyze_media(
            Path(args.file),
            settings,
            run_speech=not args.no_speech,
            run_audio=not args.no_audio,
            run_vision=not args.no_vision,
        )
    except AnalysisInputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.out:
        Path(args.out).write_text(ir.model_dump_json(indent=2))
        print(f"wrote {args.out}")
    print(f"status: {ir.status}")
    for name, run in ir.pipelines.items():
        detail = run.error or "; ".join(run.notes)
        print(f"  {name:<7} {run.status:<12} {run.provider or ''} {run.model or ''} {detail}")
    if ir.tuning and ir.capo:
        print(
            f"tuning: {ir.tuning.name} ({ir.tuning.status}), "
            f"capo: {ir.capo.fret} ({ir.capo.status})"
        )
    if ir.setup_windows:
        print("setup timeline:")
        for window in ir.setup_windows:
            capo_label = f"capo {window.capo}" if window.capo else "no capo"
            print(
                f"  {window.start:.1f}s-{window.end:.1f}s  {window.tuning_name} "
                f"({window.tuning_status}), {capo_label} ({window.capo_status})"
            )
    print(
        f"instructions: {len(ir.instructions)}, rejected: {len(ir.rejected_extractions)}, "
        f"notes: {len(ir.notes)}, conflicts: {len(ir.conflicts)}"
    )
    for c in ir.conflicts:
        print(f"  conflict [{c.kind}] {c.description}")
    for w in ir.warnings:
        print(f"  warning: {w}")
    if ir.arrangement and not args.quiet:
        print()
        print(render_ascii(ir.arrangement))
    return 0 if ir.status != "failed" else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="nofret")
    parser.add_argument("-v", "--verbose", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor", help="check local models and tools")
    models = sub.add_parser("models", help="manage local models")
    models.add_argument("action", choices=["pull"])
    analyze = sub.add_parser("analyze", help="analyze a local audio/video file you have rights to")
    analyze.add_argument("file")
    analyze.add_argument("--out", help="write the full analysis json here")
    analyze.add_argument("--no-speech", action="store_true")
    analyze.add_argument("--no-audio", action="store_true")
    analyze.add_argument("--no-vision", action="store_true")
    analyze.add_argument("--quiet", action="store_true", help="do not print the tab preview")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING)

    settings = get_settings()
    if args.command == "doctor":
        return _doctor(settings)
    if args.command == "models":
        return _pull(settings)
    if args.command == "analyze":
        return _analyze(settings, args)
    return 1


if __name__ == "__main__":
    sys.exit(main())
