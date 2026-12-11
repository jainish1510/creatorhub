"""Non-diffusion image tools (Pillow / OpenCV). Each one is labelled with the method it uses."""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from ..core.errors import AppError, ModelMissing
from ..core.proc import find_exe, run

FONT_CANDIDATES = ["Impact.ttf", "impact.ttf", "Anton-Regular.ttf", "Inter-Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf", "Arial Bold.ttf", "LiberationSans-Bold.ttf"]


def load_font(size: int, path: str | None = None) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for c in ([path] if path else []) + FONT_CANDIDATES:
        try:
            return ImageFont.truetype(c, size)
        except Exception:
            continue
    try:
        return ImageFont.load_default(size)
    except TypeError:
        return ImageFont.load_default()


def open_rgb(p: Path) -> Image.Image:
    im = Image.open(p)
    return ImageOps.exif_transpose(im)


def save(im: Image.Image, dst: Path) -> None:
    ext = dst.suffix.lower()
    if ext in (".jpg", ".jpeg"):
        im = im.convert("RGB")
        im.save(dst, quality=92)
    elif ext == ".webp":
        im.save(dst, quality=92)
    else:
        im.save(dst)


def crop(src: Path, dst: Path, x: int, y: int, w: int, h: int) -> None:
    im = open_rgb(src)
    if w < 1 or h < 1 or x < 0 or y < 0 or x + w > im.width or y + h > im.height:
        raise AppError("Crop rectangle is outside the image", 400)
    save(im.crop((x, y, x + w, y + h)), dst)


def resize(src: Path, dst: Path, width: int | None, height: int | None, mode: str = "fit") -> None:
    im = open_rgb(src)
    if not width and not height:
        raise AppError("Provide a width or a height", 400)
    if mode == "exact" and width and height:
        out = im.resize((width, height), Image.LANCZOS)
    elif mode == "fill" and width and height:
        out = ImageOps.fit(im, (width, height), Image.LANCZOS)
    else:
        w, h = width or 10**6, height or 10**6
        out = im.copy()
        out.thumbnail((w, h), Image.LANCZOS)
    save(out, dst)


def remove_background_grabcut(src: Path, dst: Path) -> dict:
    """Classical GrabCut segmentation. Works best with a clear subject and uncluttered background.
    Not a neural model: expect rougher edges than dedicated matting models."""
    import cv2

    im = open_rgb(src).convert("RGB")
    arr = np.array(im)
    scale = min(1.0, 800 / max(arr.shape[:2]))
    small = cv2.resize(arr, None, fx=scale, fy=scale) if scale < 1 else arr
    bgr = cv2.cvtColor(small, cv2.COLOR_RGB2BGR)
    h, w = bgr.shape[:2]
    mask = np.zeros((h, w), np.uint8)
    rect = (int(w * 0.04), int(h * 0.04), int(w * 0.92), int(h * 0.92))
    bgd, fgd = np.zeros((1, 65), np.float64), np.zeros((1, 65), np.float64)
    cv2.grabCut(bgr, mask, rect, bgd, fgd, 6, cv2.GC_INIT_WITH_RECT)
    m = np.where((mask == 1) | (mask == 3), 255, 0).astype("uint8")
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    m = cv2.GaussianBlur(m, (5, 5), 0)
    if scale < 1:
        m = cv2.resize(m, (arr.shape[1], arr.shape[0]), interpolation=cv2.INTER_LINEAR)
    rgba = np.dstack([arr, m])
    Image.fromarray(rgba, "RGBA").save(dst.with_suffix(".png"))
    return {"method": "opencv-grabcut", "note": "Classical segmentation (no AI model). Best on clear subjects."}


def replace_background(cutout: Path, dst: Path, color: str | None = None, image: Path | None = None, blur: float = 0) -> None:
    fg = Image.open(cutout).convert("RGBA")
    if image:
        bg = ImageOps.fit(open_rgb(image).convert("RGBA"), fg.size, Image.LANCZOS)
    else:
        bg = Image.new("RGBA", fg.size, color or "#ffffff")
    if blur:
        bg = bg.filter(ImageFilter.GaussianBlur(blur))
    bg.alpha_composite(fg)
    save(bg, dst)


def upscale(src: Path, dst: Path, factor: int = 2) -> dict:
    """Uses Real-ESRGAN (ncnn-vulkan) when installed; otherwise high-quality Lanczos resampling with mild sharpening."""
    exe = find_exe("realesrgan-ncnn-vulkan")
    if exe and factor in (2, 3, 4):
        try:
            run([exe, "-i", str(src), "-o", str(dst), "-s", str(factor)], timeout=900)
            return {"method": "realesrgan-ncnn-vulkan"}
        except Exception:
            pass
    im = open_rgb(src)
    if im.width * factor > 8192 or im.height * factor > 8192:
        raise AppError("Result would exceed 8192 px", 400)
    out = im.resize((im.width * factor, im.height * factor), Image.LANCZOS).filter(ImageFilter.UnsharpMask(radius=1.2, percent=60, threshold=2))
    save(out, dst)
    return {"method": "lanczos", "note": "Basic resampling (not AI). Install realesrgan-ncnn-vulkan in the bin folder for AI upscaling."}


def inpaint(src: Path, mask_png: Path, dst: Path, radius: int = 5) -> dict:
    """Object removal with OpenCV Telea inpainting. Good for small objects; large areas look smeared."""
    import cv2

    im = np.array(open_rgb(src).convert("RGB"))
    m = np.array(Image.open(mask_png).convert("L").resize((im.shape[1], im.shape[0])))
    m = (m > 127).astype("uint8") * 255
    m = cv2.dilate(m, np.ones((5, 5), np.uint8))
    out = cv2.inpaint(cv2.cvtColor(im, cv2.COLOR_RGB2BGR), m, radius, cv2.INPAINT_TELEA)
    save(Image.fromarray(cv2.cvtColor(out, cv2.COLOR_BGR2RGB)), dst)
    return {"method": "opencv-telea", "note": "Classical inpainting (no AI model)."}


def meme(src: Path, dst: Path, top: str = "", bottom: str = "", font_path: str | None = None) -> None:
    im = open_rgb(src).convert("RGB")
    d = ImageDraw.Draw(im)
    size = max(18, im.width // 9)

    def draw(text: str, anchor_top: bool):
        if not text:
            return
        text = text.upper()
        f = load_font(size, font_path)
        while d.textlength(text, font=f) > im.width * 0.94 and size > 12:
            nonlocal_size = f.size - 2 if hasattr(f, "size") else 12
            f = load_font(nonlocal_size, font_path)
            if nonlocal_size <= 12:
                break
        tw = d.textlength(text, font=f)
        x = (im.width - tw) / 2
        y = im.height * 0.03 if anchor_top else im.height * 0.97 - (f.size if hasattr(f, "size") else size) * 1.2
        d.text((x, y), text, font=f, fill="white", stroke_width=max(2, size // 12), stroke_fill="black")

    draw(top, True)
    draw(bottom, False)
    save(im, dst)


def palette(src: Path, k: int = 5) -> list[dict]:
    import cv2

    im = open_rgb(src).convert("RGB")
    im.thumbnail((160, 160))
    data = np.float32(np.array(im).reshape(-1, 3))
    k = max(2, min(k, 12))
    _, labels, centers = cv2.kmeans(data, k, None, (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 1.0), 3, cv2.KMEANS_PP_CENTERS)
    counts = np.bincount(labels.flatten(), minlength=k)
    order = np.argsort(-counts)
    return [{"hex": "#%02x%02x%02x" % tuple(int(v) for v in centers[i]), "share": round(float(counts[i] / counts.sum()), 3)} for i in order]


def detect_faces_x(frames: list[np.ndarray]) -> float | None:
    """Median horizontal centre (0..1) of the largest face across frames, or None."""
    import cv2

    if not hasattr(cv2, "CascadeClassifier"):
        return None  # OpenCV build without Haar support: callers fall back to a centred crop
    casc = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    xs = []
    for fr in frames:
        g = cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY)
        faces = casc.detectMultiScale(g, 1.1, 5, minSize=(max(24, g.shape[1] // 25),) * 2)
        if len(faces):
            x, y, w, h = max(faces, key=lambda f: f[2] * f[3])
            xs.append((x + w / 2) / fr.shape[1])
    return float(np.median(xs)) if len(xs) >= max(1, len(frames) // 4) else None
