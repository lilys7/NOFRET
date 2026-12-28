"""estimate fretboard axes, fret order, and uncertain string lanes from boxes."""

from typing import Literal

import numpy as np
from numpy.typing import NDArray

from app.ai.interfaces import Detection
from app.pipelines.ir import FretboardGeometry, FretLandmark, StringLane
from app.pipelines.vision.fret_detector import detect_dots, detect_frets
from app.pipelines.vision.fretboard_detector import detect_fretboards

GeometryStatus = Literal[
    "ok",
    "estimated_from_frets",
    "missing_fretboard",
    "too_few_landmarks",
]


def _center(bbox: tuple[float, float, float, float]) -> NDArray[np.float64]:
    x1, y1, x2, y2 = bbox
    return np.array([(x1 + x2) / 2.0, (y1 + y2) / 2.0], dtype=np.float64)


def _unit(vector: NDArray[np.float64]) -> NDArray[np.float64]:
    norm = float(np.linalg.norm(vector))
    if norm < 1e-6:
        return np.array([1.0, 0.0], dtype=np.float64)
    return np.asarray(vector / norm, dtype=np.float64)


def _principal_axis(points: NDArray[np.float64]) -> NDArray[np.float64]:
    centered = points - points.mean(axis=0)
    if len(points) == 1:
        return np.array([1.0, 0.0], dtype=np.float64)
    cov = np.cov(centered.T)
    if cov.shape != (2, 2):
        return np.array([1.0, 0.0], dtype=np.float64)
    values, vectors = np.linalg.eigh(cov)
    axis = vectors[:, int(np.argmax(values))]
    # keep a stable direction so fret order does not flip between frames
    if axis[0] < 0 or (abs(axis[0]) < 1e-6 and axis[1] < 0):
        axis = -axis
    return _unit(axis)


def _inside(
    bbox: tuple[float, float, float, float], point: NDArray[np.float64], pad: float
) -> bool:
    x1, y1, x2, y2 = bbox
    return bool((x1 - pad) <= point[0] <= (x2 + pad) and (y1 - pad) <= point[1] <= (y2 + pad))


def _board_from_frets(frets: list[Detection]) -> tuple[float, float, float, float]:
    xs1 = [item.bbox[0] for item in frets]
    ys1 = [item.bbox[1] for item in frets]
    xs2 = [item.bbox[2] for item in frets]
    ys2 = [item.bbox[3] for item in frets]
    pad_x = max(8.0, 0.15 * (max(xs2) - min(xs1)))
    pad_y = max(8.0, 0.15 * (max(ys2) - min(ys1)))
    return (min(xs1) - pad_x, min(ys1) - pad_y, max(xs2) + pad_x, max(ys2) + pad_y)


def estimate_geometry(detections: list[Detection]) -> FretboardGeometry:
    boards = detect_fretboards(detections)
    frets = detect_frets(detections)
    dots = detect_dots(detections)
    notes: list[str] = [
        "strings are not a detector class; six lanes are spaced across the neck and stay uncertain",
        "string numbers 1-6 are not assigned because camera orientation is unknown",
        "absolute fret numbers are unknown without a reliable nut or headstock landmark",
    ]

    board_bbox: tuple[float, float, float, float] | None = None
    board_confidence: float | None = None
    status: GeometryStatus
    if boards:
        board = boards[0]
        board_bbox = board.bbox
        board_confidence = board.confidence
        status = "ok"
        if len(boards) > 1:
            notes.append("more than one fretboard box was detected; the highest score was kept")
        pad = 0.08 * max(board.bbox[2] - board.bbox[0], board.bbox[3] - board.bbox[1], 1.0)
        frets = [item for item in frets if _inside(board.bbox, _center(item.bbox), pad)]
        dots = [item for item in dots if _inside(board.bbox, _center(item.bbox), pad)]
    elif len(frets) >= 3:
        board_bbox = _board_from_frets(frets)
        board_confidence = float(np.median([item.confidence for item in frets]))
        status = "estimated_from_frets"
        notes.append("no fretboard box was detected; the neck region was estimated from fret boxes")
    elif frets or dots:
        return FretboardGeometry(
            status="too_few_landmarks",
            fretboard_bbox=None,
            fretboard_confidence=None,
            neck_axis=None,
            cross_axis=None,
            frets=[],
            dots=[],
            strings=[],
            geometry_confidence=0.0,
            notes=[*notes, "not enough fretboard or fret boxes to estimate neck geometry"],
        )
    else:
        return FretboardGeometry(
            status="missing_fretboard",
            fretboard_bbox=None,
            fretboard_confidence=None,
            neck_axis=None,
            cross_axis=None,
            frets=[],
            dots=[],
            strings=[],
            geometry_confidence=0.0,
            notes=[*notes, "no fretboard or fret boxes were detected"],
        )

    assert board_bbox is not None
    fret_centers = np.array([_center(item.bbox) for item in frets], dtype=np.float64)
    if len(frets) >= 2:
        neck_axis = _principal_axis(fret_centers)
    else:
        width = board_bbox[2] - board_bbox[0]
        height = board_bbox[3] - board_bbox[1]
        neck_axis = np.array([1.0, 0.0] if width >= height else [0.0, 1.0], dtype=np.float64)
        notes.append("fewer than two frets; neck axis follows the longer side of the board box")
    cross_axis = _unit(np.array([-neck_axis[1], neck_axis[0]], dtype=np.float64))

    origin = _center(board_bbox)
    ordered = sorted(
        frets,
        key=lambda item: float(np.dot(_center(item.bbox) - origin, neck_axis)),
    )
    landmarks = [
        FretLandmark(
            index=index,
            center=(float(_center(item.bbox)[0]), float(_center(item.bbox)[1])),
            bbox=item.bbox,
            confidence=item.confidence,
        )
        for index, item in enumerate(ordered)
    ]

    # six lanes across the short axis of the estimated board
    corners = np.array(
        [
            [board_bbox[0], board_bbox[1]],
            [board_bbox[0], board_bbox[3]],
            [board_bbox[2], board_bbox[1]],
            [board_bbox[2], board_bbox[3]],
        ],
        dtype=np.float64,
    )
    cross_proj = (corners - origin) @ cross_axis
    neck_proj = (corners - origin) @ neck_axis
    cross_min, cross_max = float(cross_proj.min()), float(cross_proj.max())
    neck_min, neck_max = float(neck_proj.min()), float(neck_proj.max())
    strings: list[StringLane] = []
    for lane in range(6):
        offset = cross_min + (lane + 0.5) * (cross_max - cross_min) / 6.0
        start = origin + neck_axis * neck_min + cross_axis * offset
        end = origin + neck_axis * neck_max + cross_axis * offset
        strings.append(
            StringLane(
                lane=lane,
                start=(float(start[0]), float(start[1])),
                end=(float(end[0]), float(end[1])),
                string_number=None,
                uncertain=True,
            )
        )

    fret_score = min(1.0, len(landmarks) / 8.0)
    board_score = board_confidence or 0.0
    geometry_confidence = round(0.55 * board_score + 0.45 * fret_score, 4)
    if status == "estimated_from_frets":
        geometry_confidence = round(geometry_confidence * 0.7, 4)
    if len(landmarks) < 3:
        notes.append("fewer than three frets were kept; fret-space mapping stays uncertain")
        geometry_confidence = round(min(geometry_confidence, 0.45), 4)

    return FretboardGeometry(
        status=status,
        fretboard_bbox=board_bbox,
        fretboard_confidence=board_confidence,
        neck_axis=(float(neck_axis[0]), float(neck_axis[1])),
        cross_axis=(float(cross_axis[0]), float(cross_axis[1])),
        origin=(float(origin[0]), float(origin[1])),
        neck_range=(neck_min, neck_max),
        cross_range=(cross_min, cross_max),
        frets=landmarks,
        dots=[
            {
                "center": [float(_center(item.bbox)[0]), float(_center(item.bbox)[1])],
                "bbox": list(item.bbox),
                "confidence": item.confidence,
            }
            for item in dots
        ],
        strings=strings,
        geometry_confidence=geometry_confidence,
        notes=notes,
    )
