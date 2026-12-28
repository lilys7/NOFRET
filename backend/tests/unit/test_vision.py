"""fretboard geometry, finger mapping, tracking, and capo investigation."""

import httpx
import numpy as np
import pytest

from app.ai.interfaces import Detection
from app.ai.providers.roboflow_detector import RoboflowDetector, parse_roboflow_predictions
from app.pipelines.ir import VisionFrame
from app.pipelines.vision.capo_detector import inspect_capo
from app.pipelines.vision.finger_position_mapper import map_fingers
from app.pipelines.vision.geometry_estimator import estimate_geometry
from app.pipelines.vision.tracking import BoxTracker, iou
from app.pipelines.vision.vision_pipeline import observe_frame


def _box(name: str, bbox: tuple[float, float, float, float], confidence: float = 0.9) -> Detection:
    return Detection(class_name=name, confidence=confidence, bbox=bbox)


def _horizontal_neck() -> list[Detection]:
    frets = [_box("fret", (x, 140, x + 8, 220), 0.85) for x in (120, 180, 240, 300, 360, 420, 480)]
    return [_box("fretboard", (80, 140, 560, 220), 0.95), *frets]


def test_geometry_orders_frets_and_marks_strings_uncertain() -> None:
    geometry = estimate_geometry(_horizontal_neck())
    assert geometry.status == "ok"
    assert [item.index for item in geometry.frets] == list(range(7))
    assert geometry.frets[0].center[0] < geometry.frets[-1].center[0]
    assert len(geometry.strings) == 6
    assert all(lane.uncertain and lane.string_number is None for lane in geometry.strings)
    assert geometry.geometry_confidence > 0.5


def test_missing_fretboard_can_estimate_from_frets() -> None:
    frets = [_box("fret", (x, 140, x + 8, 220)) for x in (120, 180, 240, 300)]
    geometry = estimate_geometry(frets)
    assert geometry.status == "estimated_from_frets"
    assert geometry.fretboard_bbox is not None
    assert any("estimated from fret boxes" in note for note in geometry.notes)


def test_no_landmarks_stays_missing() -> None:
    geometry = estimate_geometry([_box("finger", (10, 10, 30, 40))])
    assert geometry.status == "missing_fretboard"
    assert geometry.strings == []


def test_finger_maps_to_lane_and_visible_fret_without_string_number() -> None:
    geometry = estimate_geometry(_horizontal_neck())
    # lane 2 center is about y=173; between frets at x=180 and x=240
    finger = _box("finger", (200, 165, 220, 185), 0.8)
    mapped = map_fingers([finger], geometry)
    assert len(mapped) == 1
    item = mapped[0]
    assert item.lane == 2
    assert item.string_number is None
    assert item.absolute_fret is None
    assert item.contact == "unknown"
    assert item.visible_fret_index is not None
    assert item.status in {"mapped", "uncertain"}


def test_finger_off_board_is_not_forced_onto_a_string() -> None:
    geometry = estimate_geometry(_horizontal_neck())
    mapped = map_fingers([_box("finger", (10, 10, 30, 30))], geometry)
    assert mapped[0].status == "off_fretboard"
    assert mapped[0].lane is None


def test_capo_is_not_inferred_from_frets_or_dots() -> None:
    detections = [*_horizontal_neck(), _box("dot", (240, 170, 252, 182))]
    capo = inspect_capo(detections, ["dot", "finger", "fret", "fretboard"])
    assert capo.available is False
    assert capo.detected is False
    assert capo.fret is None
    assert "no capo class" in capo.reason


def test_tracking_keeps_ids_across_overlapping_frames() -> None:
    tracker = BoxTracker()
    first = tracker.update([_box("finger", (100, 100, 140, 150))])
    second = tracker.update([_box("finger", (104, 102, 144, 152))])
    assert first[0].track_id == second[0].track_id
    assert iou((100, 100, 140, 150), (104, 102, 144, 152)) > 0.3


def test_observe_frame_never_marks_tab_ready() -> None:
    frame = observe_frame(1.5, _horizontal_neck(), BoxTracker())
    assert isinstance(frame, VisionFrame)
    assert frame.suitable_for_tab is False
    assert frame.capo.available is False
    assert frame.geometry is not None
    assert frame.detections


def test_roboflow_parser_converts_center_boxes() -> None:
    detections = parse_roboflow_predictions(
        {
            "predictions": [
                {
                    "x": 50,
                    "y": 40,
                    "width": 20,
                    "height": 10,
                    "confidence": 0.91,
                    "class": "fret",
                },
                {
                    "x": 10,
                    "y": 10,
                    "width": 4,
                    "height": 4,
                    "confidence": 0.1,
                    "class": "dot",
                },
            ]
        },
        conf_threshold=0.4,
    )
    assert len(detections) == 1
    assert detections[0].class_name == "fret"
    assert detections[0].bbox == pytest.approx((40, 35, 60, 45))


def test_roboflow_detector_uses_bearer_header() -> None:
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["authorization"] = request.headers.get("authorization", "")
        seen["url"] = str(request.url)
        return httpx.Response(
            200,
            json={
                "predictions": [
                    {
                        "x": 20,
                        "y": 20,
                        "width": 10,
                        "height": 10,
                        "confidence": 0.8,
                        "class": "finger",
                    }
                ]
            },
        )

    detector = RoboflowDetector(
        "rf-test",
        "guitar_detection-cnyil/3",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    image = np.zeros((32, 32, 3), dtype=np.uint8)
    detections = detector.detect(image)
    assert seen["authorization"] == "Bearer rf-test"
    assert "rf-test" not in seen["url"]
    assert detections[0].class_name == "finger"
