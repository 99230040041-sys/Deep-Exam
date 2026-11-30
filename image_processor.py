"""
DeepExam OpenCV Image Processing Module
Handles decoding base64 video frames, drawing bounding box overlays/watermarks,
and saving evidence snapshots to disk.
"""

import cv2
import numpy as np
import base64
import os
import time

EVIDENCE_DIR = os.path.join(os.path.dirname(__file__), 'static', 'evidence')
os.makedirs(EVIDENCE_DIR, exist_ok=True)

def decode_base64_frame(base64_str):
    """
    Decodes a base64 encoded JPEG/PNG frame into an OpenCV BGR numpy array.
    """
    if not base64_str:
        return None
    try:
        # Strip header if present (e.g. 'data:image/jpeg;base64,')
        if ',' in base64_str:
            base64_str = base64_str.split(',', 1)[1]

        image_bytes = base64.b64decode(base64_str)
        nparr = np.frombuffer(image_bytes, np.uint8)
        img_bgr = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
        return img_bgr
    except Exception as e:
        print(f"[ImageProcessor] Error decoding base64 frame: {e}")
        return None

def save_evidence_snapshot(cv_img, session_token, violation_type, bbox=None):
    """
    Annotates the OpenCV image with watermark, timestamp, and optional bounding box,
    then saves to static/evidence directory.
    Returns the relative URL path to the saved evidence image.
    """
    timestamp_str = time.strftime('%Y%m%d_%H%M%S')
    filename = f"{session_token}_{violation_type.lower().replace(' ', '_')}_{timestamp_str}.jpg"
    file_path = os.path.join(EVIDENCE_DIR, filename)

    if cv_img is None:
        # Generate a synthetic placeholder evidence frame if video frame wasn't sent
        cv_img = np.zeros((480, 640, 3), dtype=np.uint8)
        cv_img[:] = (25, 17, 11) # Slate background
        cv2.putText(cv_img, "DEEPEXAM AI EVIDENCE SNAPSHOT", (30, 60), 
                    cv2.FONT_HERSHEY_SIMPLEX, 0.75, (241, 102, 99), 2)

    # Draw Bounding Box if supplied
    if bbox and len(bbox) == 4:
        x, y, w, h = bbox
        cv2.rectangle(cv_img, (x, y), (x + w, y + h), (68, 68, 239), 2)
        cv2.putText(cv_img, violation_type.upper(), (x, max(20, y - 8)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (68, 68, 239), 2)

    # Add forensic watermark overlay
    h, w, _ = cv_img.shape
    watermark_text = f"DeepExam Proctor | {violation_type} | {time.strftime('%Y-%m-%d %H:%M:%S')}"
    cv2.rectangle(cv_img, (0, h - 28), (w, h), (15, 23, 42), -1)
    cv2.putText(cv_img, watermark_text, (12, h - 9),
                cv2.FONT_HERSHEY_SIMPLEX, 0.45, (248, 250, 252), 1)

    cv2.imwrite(file_path, cv_img)
    return f"/static/evidence/{filename}"

def save_captured_evidence(image_b64, session_id: str, event_type: str, timestamp: str | None = None) -> tuple[str, str]:
    """
    Saves full-resolution evidence JPEG and 200x150 thumbnail to evidence/<session_id>/ directory.
    Returns: (url, thumb_url)
    """
    clean_sid = "".join(c for c in str(session_id) if c.isalnum() or c in ['-', '_']) or "sess_default"
    clean_ts = (timestamp or time.strftime('%Y-%m-%d %H:%M:%S')).replace(':', '-').replace(' ', '_')
    clean_evt = "".join(c for c in str(event_type) if c.isalnum() or c in ['-', '_']).lower()

    session_dir = os.path.join(EVIDENCE_DIR, clean_sid)
    thumbs_dir = os.path.join(session_dir, 'thumbs')
    os.makedirs(thumbs_dir, exist_ok=True)

    filename = f"{clean_ts}_{clean_evt}.jpg"
    img_path = os.path.join(session_dir, filename)
    thumb_path = os.path.join(thumbs_dir, filename)

    cv_img = decode_base64_frame(image_b64)
    if cv_img is None:
        cv_img = np.zeros((480, 640, 3), dtype=np.uint8)
        cv_img[:] = (25, 17, 11)
        cv2.putText(cv_img, f"DEEPEXAM EVIDENCE: {str(event_type).upper()}", (30, 60), 
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (241, 102, 99), 2)

    cv2.imwrite(img_path, cv_img)
    cv_thumb = cv2.resize(cv_img, (200, 150))
    cv2.imwrite(thumb_path, cv_thumb)

    url = f"/static/evidence/{clean_sid}/{filename}"
    thumb_url = f"/static/evidence/{clean_sid}/thumbs/{filename}"
    return url, thumb_url

