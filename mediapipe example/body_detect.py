from __future__ import annotations

import shutil
import urllib.request
from pathlib import Path

import mediapipe as mp
import numpy as np
import streamlit as st
from PIL import Image, ImageDraw, UnidentifiedImageError


st.set_page_config(page_title="人體骨架偵測", page_icon="🧍", layout="wide")

MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/pose_landmarker/"
    "pose_landmarker_lite/float16/1/pose_landmarker_lite.task"
)
MODEL_PATH = Path.home() / ".cache" / "mediapipe" / "pose_landmarker_lite.task"

# MediaPipe Pose 的主要軀幹、手臂與腿部連線（landmark 索引）。
BODY_CONNECTIONS = (
    (11, 12),  # 左右肩
    (11, 13), (13, 15),  # 左手臂
    (12, 14), (14, 16),  # 右手臂
    (11, 23), (12, 24), (23, 24),  # 軀幹與髖部
    (23, 25), (25, 27),  # 左腿
    (24, 26), (26, 28),  # 右腿
    (27, 29), (29, 31),  # 左腳
    (28, 30), (30, 32),  # 右腳
)


def ensure_pose_model() -> Path:
    """將官方 Pose Landmarker Lite 模型下載至使用者快取資料夾。"""
    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    if MODEL_PATH.exists() and MODEL_PATH.stat().st_size > 0:
        return MODEL_PATH

    temporary_path = MODEL_PATH.with_suffix(".download")
    try:
        with urllib.request.urlopen(MODEL_URL, timeout=60) as response:
            with temporary_path.open("wb") as model_file:
                shutil.copyfileobj(response, model_file)
        temporary_path.replace(MODEL_PATH)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()
    return MODEL_PATH


@st.cache_resource(show_spinner=False)
def create_pose_landmarker(model_path: str):
    """建立新版 MediaPipe Tasks API 的人體姿勢偵測器。"""
    vision = mp.tasks.vision
    options = vision.PoseLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=model_path),
        running_mode=vision.RunningMode.IMAGE,
        num_poses=4,
        min_pose_detection_confidence=0.5,
        min_pose_presence_confidence=0.5,
        min_tracking_confidence=0.5,
    )
    return vision.PoseLandmarker.create_from_options(options)


def draw_pose(image: Image.Image, poses: list) -> Image.Image:
    """將偵測到的人體骨架與關節點繪製在圖片副本上。"""
    output = image.copy().convert("RGB")
    draw = ImageDraw.Draw(output)
    width, height = output.size
    line_width = max(2, round(min(width, height) * 0.006))
    joint_radius = max(3, round(min(width, height) * 0.009))

    for landmarks in poses:
        visible_points: dict[int, tuple[int, int]] = {}
        for index, landmark in enumerate(landmarks):
            visibility = landmark.visibility
            if visibility is not None and visibility < 0.35:
                continue
            x = int(np.clip(round(landmark.x * (width - 1)), 0, width - 1))
            y = int(np.clip(round(landmark.y * (height - 1)), 0, height - 1))
            visible_points[index] = (x, y)

        for start, end in BODY_CONNECTIONS:
            if start in visible_points and end in visible_points:
                draw.line(
                    (visible_points[start], visible_points[end]),
                    fill=(40, 220, 100),
                    width=line_width,
                )

        for x, y in visible_points.values():
            draw.ellipse(
                (x - joint_radius, y - joint_radius, x + joint_radius, y + joint_radius),
                fill=(255, 80, 60),
                outline=(255, 255, 255),
                width=max(1, line_width // 2),
            )

    return output


st.title("MediaPipe 人體骨架偵測")
st.write(
    "載入一張圖片後，左側會顯示原圖，右側會使用新版 MediaPipe Pose Landmarker "
    "偵測人體並疊上骨架。首次偵測時會自動下載官方模型。"
)

# Streamlit 的檔案載入元件會在點擊按鈕時開啟系統選檔對話方塊。
uploaded_file = st.file_uploader(
    "載入圖片",
    type=("jpg", "jpeg", "png", "webp", "bmp"),
    help="選擇一張包含人體的圖片。",
)

st.divider()
left_column, right_column = st.columns(2, gap="large")

if uploaded_file is None:
    with left_column:
        st.subheader("使用者載入的圖片")
        st.info("請先按上方的「載入圖片」按鈕選擇圖片。")
    with right_column:
        st.subheader("人體骨架偵測結果")
        st.info("偵測結果會顯示在這裡。")
else:
    try:
        original_image = Image.open(uploaded_file).convert("RGB")
    except (UnidentifiedImageError, OSError) as error:
        with left_column:
            st.subheader("使用者載入的圖片")
            st.error("無法讀取這個圖片檔，請重新選擇。")
        with right_column:
            st.subheader("人體骨架偵測結果")
            st.error(f"圖片讀取失敗：{error}")
    else:
        annotated_image = original_image.copy()
        detected_pose_count = 0
        try:
            with st.spinner("正在偵測人體骨架……"):
                model_path = ensure_pose_model()
                landmarker = create_pose_landmarker(str(model_path))
                image_array = np.asarray(original_image)
                mp_image = mp.Image(
                    image_format=mp.ImageFormat.SRGB,
                    data=image_array,
                )
                result = landmarker.detect(mp_image)
                poses = result.pose_landmarks or []
                detected_pose_count = len(poses)
                annotated_image = draw_pose(original_image, poses)
        except Exception as error:
            st.error(f"人體偵測失敗：{error}")

        with left_column:
            st.subheader("使用者載入的圖片")
            st.image(original_image, use_container_width=True)
        with right_column:
            st.subheader("人體骨架偵測結果")
            st.image(annotated_image, use_container_width=True)
            if detected_pose_count:
                st.success(f"偵測到 {detected_pose_count} 個人體姿勢。")
            elif "result" in locals():
                st.info("未偵測到人體；右側仍顯示原始圖片。")
