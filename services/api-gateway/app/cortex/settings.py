from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="CORTEX_", extra="ignore")

    database_url: str = "postgresql://cortex:cortex-local@localhost:5432/cortex"
    redis_url: str = "redis://localhost:6379/0"
    kafka_bootstrap_servers: str = "localhost:19092"
    jwt_secret: str = "replace-with-a-long-random-local-secret"
    bootstrap_operator_password: str = "change-me-local-only"
    demo_mode: bool = False
    cors_origins: str = "http://localhost:5173"
    log_level: str = "INFO"
    vision_mode: Literal["simulation", "camera"] = "simulation"
    video_source: str = "0"
    camera_id: str = "CAM-001"
    face_event_min_interval_seconds: float = 1.0
    face_detection_enabled: bool = False
    object_detector: Literal["auto", "hog", "onnx"] = "auto"
    onnx_model_path: str = ""
    object_event_min_interval_seconds: float = 0.25
    camera_longitude: float = -43.1758
    camera_latitude: float = -22.9072
    correlation_radius_meters: float = 800
    correlation_window_seconds: int = 90

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
