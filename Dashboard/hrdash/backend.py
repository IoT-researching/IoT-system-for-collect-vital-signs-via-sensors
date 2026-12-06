"""Kiểm tra sức khỏe Backend API (FastAPI của TV3). Tùy chọn: dashboard vẫn đọc trực tiếp CSDL."""
import json
import urllib.request

from . import config


def health():
    """None nếu chưa cấu hình BACKEND_API_URL; ngược lại (ok: bool, chi tiết: dict)."""
    if not config.BACKEND_API_URL:
        return None
    url = config.BACKEND_API_URL.rstrip("/") + "/health"
    try:
        with urllib.request.urlopen(url, timeout=config.BACKEND_TIMEOUT_S) as resp:  # noqa: S310
            body = resp.read().decode("utf-8", "replace")
            try:
                data = json.loads(body)
            except ValueError:
                data = {"raw": body[:200]}
            return (200 <= resp.status < 300, data)
    except Exception as exc:  # noqa: BLE001
        return (False, {"error": f"{type(exc).__name__}: {exc}"})
