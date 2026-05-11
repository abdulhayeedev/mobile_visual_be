#!/usr/bin/env bash

set -e

echo "Creating project folders..."

mkdir -p \
  app/api/v1/endpoints \
  app/core \
  app/models \
  app/schemas \
  app/services \
  app/repositories \
  app/workers \
  app/ml/pipelines \
  app/ml/models \
  app/ml/utils \
  app/ml/artifacts/pretrained \
  app/ml/artifacts/labels \
  app/utils \
  app/tests \
  alembic \
  scripts \
  storage/db \
  storage/temp_uploads \
  storage/extracted_frames \
  storage/extracted_audio \
  storage/feature_outputs \
  storage/logs

echo "Creating project files..."

touch \
  app/api/v1/endpoints/auth.py \
  app/api/v1/endpoints/users.py \
  app/api/v1/endpoints/videos.py \
  app/api/v1/endpoints/analysis.py \
  app/api/v1/endpoints/features.py \
  app/api/v1/endpoints/consent.py \
  app/api/v1/endpoints/health.py \
  app/api/v1/endpoints/reports.py \
  app/api/v1/router.py \
  app/api/deps.py \
  app/core/config.py \
  app/core/security.py \
  app/core/database.py \
  app/core/logging.py \
  app/core/constants.py \
  app/models/user.py \
  app/models/video.py \
  app/models/analysis_job.py \
  app/models/feature_result.py \
  app/models/consent.py \
  app/models/audit_log.py \
  app/schemas/auth.py \
  app/schemas/user.py \
  app/schemas/video.py \
  app/schemas/analysis.py \
  app/schemas/feature.py \
  app/schemas/consent.py \
  app/schemas/common.py \
  app/services/auth_service.py \
  app/services/video_service.py \
  app/services/analysis_service.py \
  app/services/feature_service.py \
  app/services/storage_service.py \
  app/services/consent_service.py \
  app/services/report_service.py \
  app/repositories/user_repository.py \
  app/repositories/video_repository.py \
  app/repositories/analysis_repository.py \
  app/repositories/feature_repository.py \
  app/repositories/consent_repository.py \
  app/workers/tasks_video.py \
  app/workers/tasks_audio.py \
  app/workers/tasks_analysis.py \
  app/workers/tasks_cleanup.py \
  app/ml/pipelines/visual_pipeline.py \
  app/ml/pipelines/audio_pipeline.py \
  app/ml/pipelines/multimodal_pipeline.py \
  app/ml/pipelines/preprocessing_pipeline.py \
  app/ml/models/face_detector.py \
  app/ml/models/facial_landmarks.py \
  app/ml/models/head_pose.py \
  app/ml/models/gaze_estimation.py \
  app/ml/models/emotion_embedding.py \
  app/ml/models/mfcc_extractor.py \
  app/ml/models/pitch_extractor.py \
  app/ml/models/spectral_extractor.py \
  app/ml/models/speaker_embedding.py \
  app/ml/utils/video_utils.py \
  app/ml/utils/audio_utils.py \
  app/ml/utils/image_utils.py \
  app/ml/utils/feature_utils.py \
  app/utils/file_utils.py \
  app/utils/time_utils.py \
  app/utils/ffmpeg_utils.py \
  app/utils/validators.py \
  app/tests/conftest.py \
  app/tests/test_auth.py \
  app/tests/test_videos.py \
  app/tests/test_analysis.py \
  app/tests/test_features.py \
  app/tests/test_health.py \
  app/main.py \
  scripts/seed_data.py \
  scripts/download_models.py \
  scripts/run_local.sh \
  .env \
  .env.example \
  alembic.ini \
  requirements.txt \
  Dockerfile \
  docker-compose.yml \
  README.md \
  pytest.ini

echo "Creating __init__.py files..."

touch \
  app/__init__.py \
  app/api/__init__.py \
  app/api/v1/__init__.py \
  app/api/v1/endpoints/__init__.py \
  app/core/__init__.py \
  app/models/__init__.py \
  app/schemas/__init__.py \
  app/services/__init__.py \
  app/repositories/__init__.py \
  app/workers/__init__.py \
  app/ml/__init__.py \
  app/ml/pipelines/__init__.py \
  app/ml/models/__init__.py \
  app/ml/utils/__init__.py \
  app/utils/__init__.py \
  app/tests/__init__.py

if [ ! -f storage/db/app.db ]; then
  echo "Creating SQLite database file..."
  touch storage/db/app.db
fi

chmod +x scripts/run_local.sh

echo "Project structure created successfully."
echo "Next steps:"
echo "1. chmod +x setup_project.sh"
echo "2. ./setup_project.sh"