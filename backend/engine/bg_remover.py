import os
import shutil
from collections import deque
from typing import Dict, Any, List
import numpy as np
from PIL import Image, ImageFilter


def remove_light_background(
    in_path: str,
    out_path: str,
    lum_thresh: int = 230,
    sat_thresh: int = 30,
    feather: float = 1.0,
    backup_dir: str | None = None,
) -> Dict[str, Any]:
    """
    100% Offline background remover for white / light-gray checkerboard backgrounds.
    Uses border BFS flood-fill + anti-aliased alpha feathering.
    """
    if backup_dir:
        os.makedirs(backup_dir, exist_ok=True)
        bak_path = os.path.join(backup_dir, os.path.basename(in_path))
        if not os.path.exists(bak_path):
            shutil.copy2(in_path, bak_path)

    img = Image.open(in_path).convert("RGBA")
    arr = np.array(img, dtype=np.int32)
    h, w, _ = arr.shape
    r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]

    maxc = np.maximum(np.maximum(r, g), b)
    minc = np.minimum(np.minimum(r, g), b)
    sat = maxc - minc
    lum = (r * 299 + g * 587 + b * 114) // 1000
    is_bg_cand = (lum >= lum_thresh) & (sat <= sat_thresh)

    visited = np.zeros((h, w), dtype=bool)
    q = deque()

    for x in range(w):
        if is_bg_cand[0, x]:
            visited[0, x] = True
            q.append((0, x))
        if is_bg_cand[h - 1, x]:
            visited[h - 1, x] = True
            q.append((h - 1, x))
    for y in range(h):
        if is_bg_cand[y, 0] and not visited[y, 0]:
            visited[y, 0] = True
            q.append((y, 0))
        if is_bg_cand[y, w - 1] and not visited[y, w - 1]:
            visited[y, w - 1] = True
            q.append((y, w - 1))

    while q:
        cy, cx = q.popleft()
        for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
            if 0 <= ny < h and 0 <= nx < w and not visited[ny, nx] and is_bg_cand[ny, nx]:
                visited[ny, nx] = True
                q.append((ny, nx))

    alpha = np.where(visited, 0, 255).astype(np.uint8)
    alpha_img = Image.fromarray(alpha, mode="L")
    if feather > 0:
        alpha_img = alpha_img.filter(ImageFilter.MinFilter(3))
        alpha_img = alpha_img.filter(ImageFilter.GaussianBlur(radius=feather))

    out_arr = np.array(img, dtype=np.uint8)
    out_arr[:, :, 3] = np.minimum(out_arr[:, :, 3], np.array(alpha_img))
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    Image.fromarray(out_arr, mode="RGBA").save(out_path, "PNG")

    return {
        "input": in_path,
        "output": out_path,
        "width": w,
        "height": h,
        "removed_percent": round(float(visited.mean() * 100), 1),
    }


def batch_remove_backgrounds(
    file_paths: List[str],
    lum_thresh: int = 230,
    sat_thresh: int = 30,
    feather: float = 1.0,
    overwrite_png: bool = True,
) -> List[Dict[str, Any]]:
    results = []
    for p in file_paths:
        if not os.path.exists(p):
            results.append({"input": p, "error": "File not found"})
            continue
        base, ext = os.path.splitext(p)
        out_p = f"{base}.png" if (overwrite_png or ext.lower() != ".png") else f"{base}_nobg.png"
        backup_dir = os.path.join(os.path.dirname(p), "_originals_backup")
        try:
            res = remove_light_background(p, out_p, lum_thresh, sat_thresh, feather, backup_dir)
            results.append(res)
        except Exception as e:
            results.append({"input": p, "error": str(e)})
    return results
