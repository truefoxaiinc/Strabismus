from io import BytesIO

from PIL import Image


def image_bytes(image_format: str = "PNG", size: tuple[int, int] = (8, 8)) -> bytes:
    output = BytesIO()
    Image.new("RGB", size, color=(32, 96, 160)).save(output, format=image_format)
    return output.getvalue()


def result_payload(**overrides) -> dict:
    payload = {
        "status": "orthotropic",
        "deviation_type": "none",
        "dx": 1.0,
        "dy": 1.0,
        "confidence": 0.93,
        "image_quality": "acceptable",
        "requires_professional_review": False,
        "algorithm_version": "mobile-1.0.0",
        "details": {"source": "on_device"},
    }
    payload.update(overrides)
    return payload
