"""map finger boxes onto uncertain string lanes and visible fret spaces."""

import numpy as np
from numpy.typing import NDArray

from app.ai.interfaces import Detection
from app.pipelines.ir import FingerObservation, FretboardGeometry


def _center(bbox: tuple[float, float, float, float]) -> NDArray[np.float64]:
    x1, y1, x2, y2 = bbox
    return np.array([(x1 + x2) / 2.0, (y1 + y2) / 2.0], dtype=np.float64)


def map_fingers(fingers: list[Detection], geometry: FretboardGeometry) -> list[FingerObservation]:
    observations: list[FingerObservation] = []
    usable = (
        geometry.status in {"ok", "estimated_from_frets"}
        and geometry.origin is not None
        and geometry.neck_axis is not None
        and geometry.cross_axis is not None
        and geometry.neck_range is not None
        and geometry.cross_range is not None
        and len(geometry.strings) == 6
    )
    for finger in fingers:
        notes = [
            "pressing versus hovering cannot be decided from a finger box alone",
            "string numbers stay unset while lane numbering is uncertain",
        ]
        if not usable:
            observations.append(
                FingerObservation(
                    bbox=finger.bbox,
                    confidence=finger.confidence,
                    status="uncertain",
                    contact="unknown",
                    notes=[*notes, "finger mapping needs fretboard geometry"],
                )
            )
            continue

        assert geometry.origin is not None
        assert geometry.neck_axis is not None
        assert geometry.cross_axis is not None
        assert geometry.neck_range is not None
        assert geometry.cross_range is not None
        origin = np.array(geometry.origin, dtype=np.float64)
        neck_axis = np.array(geometry.neck_axis, dtype=np.float64)
        cross_axis = np.array(geometry.cross_axis, dtype=np.float64)
        point = _center(finger.bbox)
        neck_pos = float(np.dot(point - origin, neck_axis))
        cross_pos = float(np.dot(point - origin, cross_axis))
        neck_min, neck_max = geometry.neck_range
        cross_min, cross_max = geometry.cross_range
        neck_pad = 0.08 * max(neck_max - neck_min, 1.0)
        cross_pad = 0.12 * max(cross_max - cross_min, 1.0)
        if not (
            neck_min - neck_pad <= neck_pos <= neck_max + neck_pad
            and cross_min - cross_pad <= cross_pos <= cross_max + cross_pad
        ):
            observations.append(
                FingerObservation(
                    bbox=finger.bbox,
                    confidence=finger.confidence,
                    status="off_fretboard",
                    contact="unknown",
                    notes=[*notes, "finger center is outside the estimated fretboard"],
                )
            )
            continue

        span = max(cross_max - cross_min, 1.0)
        lane_width = span / 6.0
        lane = int(np.clip((cross_pos - cross_min) / lane_width, 0, 5))
        lane_center = cross_min + (lane + 0.5) * lane_width
        lane_uncertain = abs(cross_pos - lane_center) > 0.35 * lane_width

        visible_fret_index: int | None = None
        if len(geometry.frets) >= 2:
            projections = [
                float(np.dot(np.array(item.center, dtype=np.float64) - origin, neck_axis))
                for item in geometry.frets
            ]
            for index in range(len(projections) - 1):
                left, right = projections[index], projections[index + 1]
                if left <= neck_pos <= right:
                    visible_fret_index = index + 1
                    break
            if visible_fret_index is None:
                notes.append("finger is not between two ordered visible frets")

        mapped = not (
            lane_uncertain
            or visible_fret_index is None
            or geometry.geometry_confidence < 0.5
            or geometry.status != "ok"
            or len(geometry.frets) < 3
        )
        if not mapped:
            notes.append("lane, fret space, or geometry confidence is not reliable enough")

        observations.append(
            FingerObservation(
                bbox=finger.bbox,
                confidence=finger.confidence,
                status="mapped" if mapped else "uncertain",
                contact="unknown",
                lane=lane,
                string_number=None,
                visible_fret_index=visible_fret_index,
                absolute_fret=None,
                notes=notes,
            )
        )
    return observations
