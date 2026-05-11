from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "Audio Visual Analysis Backend"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = True

    DATABASE_URL: str = "sqlite:///./storage/db/app.db"

    SECRET_KEY: str = "change-this-secret-in-production"
    ALGORITHM: str = "HS256"
    # JWT lifetimes: access 1 day, refresh 7 days (override via env).
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 24 * 60  # 1 day
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    MEDIA_ROOT: str = "storage"
    TEMP_UPLOADS_DIR: str = "storage/temp_uploads"
    EXTRACTED_FRAMES_DIR: str = "storage/extracted_frames"
    EXTRACTED_AUDIO_DIR: str = "storage/extracted_audio"
    FEATURE_OUTPUTS_DIR: str = "storage/feature_outputs"
    LOG_DIR: str = "storage/logs"

    # Video analysis (mobile uploads): size limits, sampling, no permanent retention of user media.
    MAX_VIDEO_UPLOAD_BYTES: int = 50 * 1024 * 1024  # 50 MiB
    ALLOWED_VIDEO_EXTENSIONS: tuple[str, ...] = (
        ".mp4",
        ".mov",
        ".m4v",
        ".webm",
        ".avi",
        ".mkv",
    )
    MAX_FRAMES_TO_SAMPLE: int = 36
    AUDIO_EXTRACT_SAMPLE_RATE: int = 16_000
    MFCC_N_COEFF: int = 13

    # Hugging Face classification routes (optional torch/transformers stack).
    MAX_AUDIO_UPLOAD_BYTES: int = 20 * 1024 * 1024  # 20 MiB
    ALLOWED_AUDIO_EXTENSIONS: tuple[str, ...] = (".wav", ".flac")
    HF_CLASSIFY_MAX_FRAMES: int = 5
    HF_CLASSIFY_MAX_AUDIO_SECONDS: int = 5

    # Multimodal Wav2Vec2 ER + MobileNetV2 fusion (see ``POST /multimodal-predict``).
    MULTIMODAL_MAX_FRAMES: int = 8
    MULTIMODAL_FUSION_CHECKPOINT: str = Field(
        default="",
        description="Optional path to fusion MLP state_dict (.pt); empty = random fusion weights.",
    )

    # HTTP hardening (TLS termination is still required in production, e.g. reverse proxy).
    CORS_ALLOW_ORIGINS: str = Field(
        default="*",
        description="Comma-separated origins, or * for development.",
    )
    ALLOWED_HOSTS: str = Field(
        default="*",
        description="Comma-separated hostnames for TrustedHostMiddleware, or * to disable.",
    )

    @property
    def cors_origins_list(self) -> list[str]:
        s = self.CORS_ALLOW_ORIGINS.strip()
        if s == "*":
            return ["*"]
        return [x.strip() for x in s.split(",") if x.strip()]

    @property
    def allowed_hosts_list(self) -> list[str]:
        s = self.ALLOWED_HOSTS.strip()
        if s == "*":
            return []
        return [x.strip() for x in s.split(",") if x.strip()]

    def ensure_storage_dirs(self) -> None:
        Path(self.MEDIA_ROOT).mkdir(parents=True, exist_ok=True)
        for sub in (
            self.TEMP_UPLOADS_DIR,
            self.EXTRACTED_FRAMES_DIR,
            self.EXTRACTED_AUDIO_DIR,
            self.FEATURE_OUTPUTS_DIR,
            self.LOG_DIR,
        ):
            Path(sub).mkdir(parents=True, exist_ok=True)
        if self.DATABASE_URL.startswith("sqlite:///"):
            db_file = self.DATABASE_URL.replace("sqlite:///", "", 1)
            Path(db_file).parent.mkdir(parents=True, exist_ok=True)


settings = Settings()
