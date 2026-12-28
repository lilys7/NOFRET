"""optional hosted object detection via the roboflow serverless api.

this provider runs only when VISION_PROVIDER=roboflow. a missing local onnx model
never falls through to this class.
"""

from typing import Any

import cv2
import httpx
import numpy as np
from numpy.typing import NDArray

from app.ai.errors import ProviderError, ProviderUnavailableError
from app.ai.interfaces import Detection


def parse_roboflow_predictions(
    payload: dict[str, Any], *, conf_threshold: float
) -> list[Detection]:
    detections: list[Detection] = []
    for item in payload.get("predictions") or []:
        confidence = float(item.get("confidence") or 0.0)
        if confidence < conf_threshold:
            continue
        class_name = str(item.get("class") or item.get("class_name") or "").strip()
        if not class_name:
            continue
        cx = float(item["x"])
        cy = float(item["y"])
        width = float(item["width"])
        height = float(item["height"])
        detections.append(
            Detection(
                class_name=class_name,
                confidence=round(confidence, 4),
                bbox=(cx - width / 2, cy - height / 2, cx + width / 2, cy + height / 2),
            )
        )
    return sorted(detections, key=lambda d: (-d.confidence, d.class_name))


class RoboflowDetector:
    name = "roboflow"

    def __init__(
        self,
        api_key: str | None,
        model_id: str,
        *,
        api_url: str = "https://serverless.roboflow.com",
        conf_threshold: float = 0.4,
        timeout_seconds: float = 30.0,
        client: httpx.Client | None = None,
    ) -> None:
        if not api_key:
            raise ProviderUnavailableError(self.name, "ROBOFLOW_API_KEY is not set")
        if not model_id.strip():
            raise ProviderUnavailableError(self.name, "ROBOFLOW_MODEL_ID is not set")
        self.model = model_id
        self._api_key = api_key
        self._api_url = api_url.rstrip("/")
        self._conf_threshold = conf_threshold
        self._timeout = timeout_seconds
        self._client = client

    def detect(self, image_bgr: NDArray[np.uint8]) -> list[Detection]:
        ok, encoded = cv2.imencode(".jpg", image_bgr)
        if not ok:
            raise ProviderError(self.name, "could not encode frame as jpeg")
        url = f"{self._api_url}/{self.model}"
        headers = {"Authorization": f"Bearer {self._api_key}"}
        params = {"confidence": self._conf_threshold}
        try:
            if self._client is not None:
                response = self._client.post(
                    url,
                    headers=headers,
                    params=params,
                    files={"file": ("frame.jpg", encoded.tobytes(), "image/jpeg")},
                    timeout=self._timeout,
                )
            else:
                with httpx.Client(timeout=self._timeout) as client:
                    response = client.post(
                        url,
                        headers=headers,
                        params=params,
                        files={"file": ("frame.jpg", encoded.tobytes(), "image/jpeg")},
                    )
        except httpx.TimeoutException as exc:
            raise ProviderError(self.name, "roboflow inference timed out") from exc
        except httpx.HTTPError as exc:
            raise ProviderError(self.name, f"roboflow request failed: {exc}") from exc
        if response.status_code in {401, 403}:
            raise ProviderUnavailableError(self.name, "roboflow rejected the api key")
        if response.status_code >= 400:
            raise ProviderError(
                self.name, f"roboflow inference failed with http {response.status_code}"
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise ProviderError(self.name, "roboflow returned non-json output") from exc
        if not isinstance(payload, dict):
            raise ProviderError(self.name, "roboflow returned an unexpected payload")
        return parse_roboflow_predictions(payload, conf_threshold=self._conf_threshold)
