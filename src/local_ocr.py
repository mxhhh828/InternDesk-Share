"""本机 OCR。只加载随包附带的 PP-OCR 模型，不下载、不上传。"""

from functools import lru_cache
from io import BytesIO
from threading import Lock

_engine_lock = Lock()


@lru_cache(maxsize=1)
def engine():
    from rapidocr_onnxruntime import RapidOCR

    return RapidOCR(
        intra_op_num_threads=2,
        inter_op_num_threads=1,
        use_cls=False,
        max_side_len=1900,
        det_limit_side_len=1200,
        det_limit_type="max",
    )


def read(data):
    import numpy as np
    from PIL import Image, ImageOps

    from windows_io import line_text

    with Image.open(BytesIO(data)) as im:
        if im.format not in ("PNG", "JPEG", "BMP", "TIFF"):
            raise ValueError("仅识别 PNG、JPG 和 BMP 格式的招聘图片")
        w, h = im.size
        if w * h > 54_000_000 or max(w, h) > 60000:
            raise ValueError("图片像素过多，请拆分后导入")
        photo = ImageOps.exif_transpose(im)
        w, h = photo.size
        if w > 5400:
            raise ValueError("图片过宽，请分栏后补充")
        page = []
        with _engine_lock:
            worker = engine()
            for y in range(0, h, 1800):
                top = max(0, y - 95)
                im_slice = photo.crop((0, top, w, min(h, y + 1895)))
                if im_slice.mode in ("RGBA", "LA") or "transparency" in im_slice.info:
                    rgba = im_slice.convert("RGBA")
                    im_slice = Image.new("RGB", rgba.size, "white")
                    im_slice.paste(rgba, mask=rgba.getchannel("A"))
                arr = np.ascontiguousarray(
                    np.asarray(im_slice.convert("RGB"))[:, :, ::-1]
                )
                if not arr.size or (int(arr.max()) - int(arr.min()) < 8):
                    continue
                lines, _ = worker(arr, use_cls=False)
                for box, text, score in lines or []:
                    center = top + sum(point[1] for point in box) / 4
                    if y <= center < y + 1800:
                        page.append(line_text(text))
    return "\n".join(page)
