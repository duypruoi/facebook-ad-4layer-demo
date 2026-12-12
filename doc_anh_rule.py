#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Bộ phân tích & dựng lại quảng cáo Facebook offline (chế độ 'rule'):
- Hỗ trợ mọi loại ảnh đầu vào: ảnh chụp Facebook Light Mode, Dark Mode (kể cả khi có viền chụp màn hình),
  hoặc ảnh Poster quảng cáo rời.
- Kết hợp phân tích hình học vùng nền với mốc neo giao diện Facebook ('Được tài trợ', 'Ẩn bớt'/'Xem thêm',
  nhãn 'MESSENGER'/domain, nút CTA) để tách tuyệt đối 4 vùng: Header -> Primary Text -> Media Image -> Footer.
- Dựng lại mẫu mới giữ đúng cấu trúc 4 lớp (cảm xúc Lớp 1, chiến thuật Lớp 2, khung 3x3 & 5 ô chữ Lớp 3, offer Lớp 4)
  và đảm bảo không trùng lặp giữa các đoạn text_in_image.
"""

import base64
import difflib
import json
import os
import re
import subprocess
import tempfile
import unicodedata
from pathlib import Path
from PIL import Image, ImageEnhance, ImageOps, ImageStat

import cau_truc_du_lieu as M
import kiem_tra_du_lieu as kt

ROOT = Path(__file__).resolve().parent

_EASY_OCR_READER = None
_EASY_OCR_UNAVAILABLE = False
_RAPID_OCR_INSTANCE = None

_VN_PHRASE_MAP = {
    "duoc tai tro": "Được tài trợ",
    "ai noi": "Ai nói",
    "dua tre": "đứa trẻ",
    "hieu chuyen": "hiểu chuyện",
    "moi co keo": "mới có kẹo",
    "co keo": "có kẹo",
    "tre hu": "trẻ hư",
    "chang the co qua": "chẳng thể có quà",
    "ngon ngap thit": "NGON NGẬP THỊT",
    "ngap thit": "NGẬP THỊT",
    "deal ngap tran": "DEAL NGẬP TRÀN",
    "ngap tran": "NGẬP TRÀN",
    "ban doi": "Bạn Đời",
    "bst nhan cau hon": "BST Nhẫn Cầu Hôn",
    "nhan cau hon": "nhẫn cầu hôn",
    "tham khao ngay tai": "Tham khảo ngay tại",
    "xem them": "Xem thêm",
    "an bot": "Ẩn bớt",
    "tim hieu them": "Tìm hiểu thêm",
    "mua ngay": "Mua ngay",
    "dang ky ngay": "Đăng ký ngay",
    "gui tin nhan": "Gửi tin nhắn",
    "nhan bao gia": "Nhận báo giá",
    "nhan uu dai": "Nhận ưu đãi",
    "dat lich ngay": "Đặt lịch ngay",
    "dat ngay": "Đặt ngay",
    "hoc bong": "học bổng",
    "ho tro": "hỗ trợ",
    "uu tien": "Ưu tiên",
    "nguoi hoc": "Người học",
    "tren toan quoc": "trên toàn quốc",
    "toan quoc": "toàn quốc",
    "dang ky": "đăng ký",
    "nhan duoc": "nhận được",
    "kip thoi": "kịp thời",
    "thuc su": "thực sự",
    "hien tai": "hiện tại",
    "chinh thuc": "Chính thức",
    "chinh hang": "chính hãng",
    "trien khai": "Triển khai",
    "quoc te": "quốc tế",
    "viet nam": "Việt Nam",
    "trang suc": "trang sức",
    "kim cuong": "kim cương",
    "xuc xich": "xúc xích",
    "tra sua": "trà sữa",
    "ca phe": "cà phê",
    "nha khoa": "nha khoa",
    "boc rang su": "bọc răng sứ",
    "kham tong quat": "khám tổng quát",
    "khuyen mai": "khuyến mãi",
    "mien phi": "miễn phí",
    "giam gia": "giảm giá",
    "giam ngay": "giảm ngay",
    "tang ngay": "tặng ngay",
    "san pham": "sản phẩm",
    "dich vu": "dịch vụ",
    "tro choi dien tu": "Trò chơi điện tử",
    "dau truong chan ly": "Đấu Trường Chân Lý",
    "chuong trinh": "chương trình",
    "thong tin": "thông tin",
    "thong bao": "thông báo",
    "uu dai": "ưu đãi",
    "dat lich": "đặt lịch",
    "dat hang": "đặt hàng",
    "giao hang": "giao hàng",
    "tu van": "tư vấn",
    "qua tang": "quà tặng",
    "mua 1 tang 1": "mua 1 tặng 1",
    "gia dinh": "gia đình",
    "tre em": "trẻ em",
    "suc khoe": "sức khỏe",
    "lam dep": "làm đẹp",
    "thoi trang": "thời trang",
    "bo suu tap": "bộ sưu tập",
    "thom ngon": "thơm ngon",
    "dam da": "đậm đà",
    "dinh duong": "dinh dưỡng",
    "chat luong": "chất lượng",
    "an toan": "an toàn",
    "gia soc": "giá sốc",
    "giai thuong": "giải thưởng",
    "giai dac biet": "Giải Đặc Biệt",
    "trung thuong": "trúng thưởng",
    "phan qua": "phần quà",
    "tuyen sinh": "tuyển sinh",
    "khoa hoc": "khóa học",
    "tieng anh": "tiếng Anh",
    "giao vien": "giáo viên",
    "hoc vien": "học viên",
    "sinh vien": "sinh viên",
    "cam ket": "cam kết",
    "bao hanh": "bảo hành",
    "hoan tien": "hoàn tiền",
    "mien phi van chuyen": "miễn phí vận chuyển",
    "giam den": "giảm đến",
    "chi tu": "chỉ từ",
    "so luong co han": "số lượng có hạn",
    "duy nhat hom nay": "duy nhất hôm nay",
    "cuoi tuan": "cuối tuần",
    "khach hang": "khách hàng",
    "trai nghiem": "trải nghiệm",
    "cong nghe": "công nghệ",
    "hien dai": "hiện đại",
    "dac biet": "đặc biệt",
    "hap dan": "hấp dẫn",
    "tuyet voi": "tuyệt vời",
    "chuyen nghiep": "chuyên nghiệp",
    "uy tin": "uy tín",
    "dang cap": "đẳng cấp",
    "sang trong": "sang trọng",
    "tinh te": "tinh tế",
    "nang dong": "năng động",
    "tre trung": "trẻ trung",
    "tu tin": "tự tin",
    "hoan hao": "hoàn hảo",
    "doc quyen": "độc quyền",
    "chinh sach": "chính sách",
    "dieu kien": "điều kiện",
    "ap dung": "áp dụng",
    "lien he": "liên hệ",
    "chi tiet": "chi tiết",
    "xem chi tiet": "Xem chi tiết",
    "nhan ngay": "Nhận ngay",
    "kham pha ngay": "Khám phá ngay",
    "luu y": "Lưu ý",
    "hoa don": "hóa đơn",
    "bo lat": "Bơ lạt",
    "tu nhien": "tự nhiên",
    "he thong cua hang": "hệ thống cửa hàng",
    "cua hang": "cửa hàng",
    "bai quang cao": "bài quảng cáo",
    "quang cao": "quảng cáo",
    "phat ma": "phát mã",
    "truc tiep": "trực tiếp",
    "suot thoi gian dien ra": "suốt thời gian diễn ra",
    "thoi gian hieu luc": "thời gian hiệu lực",
    "gia tri su dung": "giá trị sử dụng",
    "duy nhat": "duy nhất",
    "ihu vien": "lưu",
    "cuể": "củ",
    "hợp vớỉ": "hợp với",
    "chi với": "chỉ với",
    "thực tếvề": "thực tế về",
}

_FOOTER_PLATFORM_BADGES = {
    "MESSENGER",
    "WHATSAPP",
    "INSTAGRAM",
    "FACEBOOK",
    "ZALO",
}


def _bo_dau_tieng_viet(s: str) -> str:
    s = (s or "").replace("đ", "d").replace("Đ", "D")
    s = unicodedata.normalize("NFD", s)
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", s).strip().lower()


def chuan_hoa_chinh_ta_viet(text: str) -> str:
    """Chuẩn hóa khoảng trắng, dấu câu, lỗi nhầm ký tự OCR và khôi phục dấu tiếng Việt chuẩn xác."""
    if not text:
        return ""
    out = unicodedata.normalize("NFC", str(text))
    out = re.sub(r"[ \t]+", " ", out).strip()

    out = re.sub(r"([A-ZÀ-Ỹ]{2,})([A-Z]-[A-Z])", r"\1 \2", out)
    out = re.sub(r"\bLuu\s*ý\b", "Lưu ý", out, flags=re.IGNORECASE)
    out = re.sub(r"\bLưuý\b", "Lưu ý", out, flags=re.IGNORECASE)
    out = re.sub(r"\bChuong\s+trình\b", "Chương trình", out)
    out = re.sub(r"\bchuong\s+trình\b", "chương trình", out)
    out = re.sub(r"\b([A-Za-zÀ-ỹ]{2,}?)([A-Za-zÀ-ỹ])\2{2,}\b", r"\1\2", out)

    def _sua_0_trong_tu_hoa(m):
        w = m.group(0)
        if re.search(r"[A-ZÀ-Ỹ]", w) and not re.match(r"^\d+[A-ZÀ-Ỹ]*$", w):
            return w.replace("0", "O")
        return w

    out = re.sub(r"\b[A-ZÀ-Ỹ0]{3,}\b", _sua_0_trong_tu_hoa, out)
    out = re.sub(
        r"([a-zà-ỹ]{2,})(về|và|cho|của|là|với|trong|từ)([a-zà-ỹ]{2,})",
        r"\1 \2 \3",
        out,
        flags=re.IGNORECASE,
    )
    out = re.sub(r"\s+([,.;:!?%])", r"\1", out)
    out = re.sub(r"([,;:])([^\s\d/.,;:])", r"\1 \2", out)
    out = re.sub(r"\(\s+", "(", out)
    out = re.sub(r"\s+\)", ")", out)

    for raw_k, accent_v in sorted(_VN_PHRASE_MAP.items(), key=lambda x: -len(x[0])):
        pat = re.compile(r"(?<![a-zA-Z0-9À-ỹ])" + re.escape(raw_k) + r"(?![a-zA-Z0-9À-ỹ])", re.IGNORECASE)

        def _rep(m, target=accent_v):
            matched = m.group(0)
            if matched.isupper():
                return target.upper()
            if matched and matched[0].isupper():
                return target[0].upper() + target[1:]
            return target

        out = pat.sub(_rep, out)

    return re.sub(r"\s+", " ", out).strip()


def _khoi_phuc_dau_tieng_viet(text: str) -> str:
    return chuan_hoa_chinh_ta_viet(text)


class _RapidOcrAdapter:
    """Lớp bọc giúp RapidOCR hoạt động giống hệt giao diện reader.readtext() của EasyOCR."""
    def __init__(self):
        from rapidocr_onnxruntime import RapidOCR
        self._engine = RapidOCR()

    def readtext(self, image, detail=1, **kwargs):
        from pathlib import Path
        img_input = str(image) if isinstance(image, Path) else image
        result, _ = self._engine(img_input)
        if not result:
            return []
        if detail == 0:
            return [str(item[1]).strip() for item in result if len(item) >= 2 and str(item[1]).strip()]
        return [
            (item[0], str(item[1]).strip(), float(item[2]) if len(item) > 2 else 0.9)
            for item in result
            if len(item) >= 2 and str(item[1]).strip()
        ]


def _get_easy_ocr():
    global _EASY_OCR_READER, _EASY_OCR_UNAVAILABLE
    if os.environ.get("RENDER") or _EASY_OCR_UNAVAILABLE:
        return None
    if _EASY_OCR_READER is None:
        try:
            import easyocr
            _EASY_OCR_READER = easyocr.Reader(["vi", "en"], gpu=False, verbose=False)
        except Exception:
            try:
                _EASY_OCR_READER = _RapidOcrAdapter()
            except Exception:
                _EASY_OCR_UNAVAILABLE = True
                return None
    return _EASY_OCR_READER


def _get_rapid_ocr():
    global _RAPID_OCR_INSTANCE
    if _RAPID_OCR_INSTANCE is None:
        from rapidocr_onnxruntime import RapidOCR
        _RAPID_OCR_INSTANCE = RapidOCR()
    return _RAPID_OCR_INSTANCE


def _group_boxes_to_lines(boxes: list[dict], uw: int, uh: int) -> list[dict]:
    if not boxes:
        return []
    boxes.sort(key=lambda b: (b["yc"], b["x_min"]))
    lines = []
    for b in boxes:
        placed = False
        for ln in lines:
            tol = max(10.0, 0.55 * max(ln["h"], b["h"]))
            if abs(b["yc"] - ln["yc"]) <= tol:
                ln["items"].append(b)
                n = len(ln["items"])
                ln["yc"] = (ln["yc"] * (n - 1) + b["yc"]) / n
                ln["h"] = max(ln["h"], b["h"])
                placed = True
                break
        if not placed:
            lines.append({"yc": b["yc"], "h": b["h"], "items": [b]})

    lines.sort(key=lambda ln: ln["yc"])
    out = []
    for ln in lines:
        ln["items"].sort(key=lambda it: it["x_min"])
        merged_txt = " ".join(it["txt"] for it in ln["items"]).strip()
        if merged_txt:
            y_min_v = min(it["y_min"] for it in ln["items"])
            y_max_v = max(it["y_max"] for it in ln["items"])
            out.append({
                "y": ln["yc"] / max(uh, 1),
                "y_min": y_min_v / max(uh, 1),
                "y_max": y_max_v / max(uh, 1),
                "x_min": min(it["x_min"] for it in ln["items"]) / max(uw, 1),
                "x_max": max(it["x_max"] for it in ln["items"]) / max(uw, 1),
                "h": ln["h"] / max(uh, 1),
                "txt": merged_txt,
                "items": [
                    {
                        "x_min": it["x_min"] / max(uw, 1),
                        "x_max": it["x_max"] / max(uw, 1),
                        "y": it["yc"] / max(uh, 1),
                        "y_min": it["y_min"] / max(uh, 1),
                        "y_max": it["y_max"] / max(uh, 1),
                        "h": it["h"] / max(uh, 1),
                        "txt": it["txt"],
                    }
                    for it in ln["items"]
                ],
            })
    return out


def _tien_xu_ly_anh_ocr(pil_img: Image.Image, invert: bool = False, sharpen: bool = False) -> Image.Image:
    img = pil_img.convert("RGB")
    if invert:
        img = ImageOps.invert(img)
    if not sharpen:
        return img
    try:
        import cv2
        import numpy as np
        arr = np.array(img)
        bgr = cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)
        denoised = cv2.bilateralFilter(bgr, d=5, sigmaColor=30, sigmaSpace=30)
        blur = cv2.GaussianBlur(denoised, (0, 0), 1.0)
        sharp = cv2.addWeighted(denoised, 1.22, blur, -0.22, 0)
        rgb = cv2.cvtColor(sharp, cv2.COLOR_BGR2RGB)
        return Image.fromarray(rgb)
    except Exception:
        return ImageEnhance.Contrast(img).enhance(1.12)


def _ocr_easy_boxes(up_img: Image.Image, allow_invert_retry: bool = True, sharpen: bool = False) -> list[dict]:
    reader = _get_easy_ocr()
    if reader is None:
        return []
    try:
        import numpy as np
        uw, uh = up_img.size

        def _run_pass(img_obj: Image.Image) -> list[dict]:
            arr = np.array(img_obj)
            raw = reader.readtext(arr, detail=1, paragraph=False, width_ths=0.38)
            out_b = []
            for bbox, txt, conf in raw:
                s = str(txt or "").strip()
                if not s or (conf is not None and float(conf) < 0.24):
                    continue
                xs = [float(pt[0]) for pt in bbox]
                ys = [float(pt[1]) for pt in bbox]
                x_min, x_max = min(xs), max(xs)
                y_min, y_max = min(ys), max(ys)
                out_b.append({
                    "x_min": x_min,
                    "x_max": x_max,
                    "y_min": y_min,
                    "y_max": y_max,
                    "yc": (y_min + y_max) / 2.0,
                    "h": max(y_max - y_min, 8.0),
                    "txt": s,
                    "conf": float(conf or 0.5),
                })
            return out_b

        std_img = _tien_xu_ly_anh_ocr(up_img, invert=False, sharpen=sharpen)
        boxes = _run_pass(std_img)

        if allow_invert_retry and len(boxes) <= 1 and uw * uh >= 120000:
            st = ImageStat.Stat(up_img.convert("L"))
            if st.stddev[0] > 28 and st.mean[0] < 135:
                inv_img = _tien_xu_ly_anh_ocr(up_img, invert=True, sharpen=sharpen)
                inv_boxes = _run_pass(inv_img)
                if len(inv_boxes) > len(boxes):
                    boxes = inv_boxes

        return _group_boxes_to_lines(boxes, uw, uh)
    except Exception:
        return []


def _ocr_windows_vi_strict(pil_img: Image.Image) -> list[dict]:
    fd, tmp_name = tempfile.mkstemp(suffix=".png", prefix="ocr_win_vi_")
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        pil_img.save(tmp_path, format="PNG")
        _, norm_h = pil_img.size
        ps_script = "\n".join([
            "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8",
            "$ErrorActionPreference = 'Stop'",
            "Add-Type -AssemblyName System.Runtime.WindowsRuntime",
            "$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime]",
            "$null = [Windows.Storage.FileAccessMode, Windows.Storage, ContentType=WindowsRuntime]",
            "$null = [Windows.Storage.Streams.IRandomAccessStream, Windows.Storage.Streams, ContentType=WindowsRuntime]",
            "$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime]",
            "$null = [Windows.Graphics.Imaging.SoftwareBitmap, Windows.Graphics.Imaging, ContentType=WindowsRuntime]",
            "$null = [Windows.Media.Ocr.OcrEngine, Windows.Media.Ocr, ContentType=WindowsRuntime]",
            "$null = [Windows.Media.Ocr.OcrResult, Windows.Media.Ocr, ContentType=WindowsRuntime]",
            "$null = [Windows.Globalization.Language, Windows.Globalization, ContentType=WindowsRuntime]",
            "$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]",
            "function Await($t, $r) { $m = $asTask.MakeGenericMethod($r); $nt = $m.Invoke($null, @($t)); $nt.Wait(-1) | Out-Null; return $nt.Result }",
            "$e = $null",
            "$langs = [Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages",
            "foreach ($lg in $langs) { if ($lg.LanguageTag -like 'vi*') { $e = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($lg); if ($null -ne $e) { break } } }",
            "if ($null -eq $e) { exit 0 }",
            "$f = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($env:OCR_IMG_PATH)) ([Windows.Storage.StorageFile])",
            "$s = Await ($f.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])",
            "$d = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($s)) ([Windows.Graphics.Imaging.BitmapDecoder])",
            "$b = Await ($d.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])",
            "$res = Await ($e.RecognizeAsync($b)) ([Windows.Media.Ocr.OcrResult])",
            "foreach ($ln in $res.Lines) {",
            "  $sumY = 0.0; $cntW = 0",
            "  foreach ($wd in $ln.Words) { $sumY += [double]$wd.BoundingRect.Y; $cntW++ }",
            "  $yc = if ($cntW -gt 0) { $sumY / $cntW } else { 0.0 }",
            "  Write-Output ('{0:F1}|{1}' -f $yc, $ln.Text)",
            "}",
        ])
        encoded_ps = base64.b64encode(ps_script.encode("utf-16le")).decode("ascii")
        env = os.environ.copy()
        env["OCR_IMG_PATH"] = str(tmp_path.resolve())
        p = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded_ps],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=25,
            env=env,
        )
        items = []
        for raw in (p.stdout or "").splitlines():
            if "|" in raw:
                ys, txt = raw.split("|", 1)
                txt = txt.strip()
                if txt:
                    try:
                        yr = float(ys) / max(norm_h, 1)
                        items.append({
                            "y": yr,
                            "y_min": max(0.0, yr - 0.02),
                            "y_max": min(1.0, yr + 0.02),
                            "x_min": 0.05,
                            "x_max": 0.9,
                            "h": 0.04,
                            "txt": txt,
                            "items": [{"x_min": 0.05, "x_max": 0.9, "y": yr, "y_min": max(0.0, yr - 0.02), "y_max": min(1.0, yr + 0.02), "h": 0.04, "txt": txt}],
                        })
                    except ValueError:
                        pass
        return items
    except Exception:
        return []
    finally:
        try:
            tmp_path.unlink(missing_ok=True)
        except Exception:
            pass


def _ocr_rapid_crop(up_img: Image.Image) -> list[dict]:
    fd, tmp_name = tempfile.mkstemp(suffix=".png", prefix="ocr_rap_")
    os.close(fd)
    tmp_p = Path(tmp_name)
    try:
        up_img.save(tmp_p, format="PNG")
        uw, uh = up_img.size
        ocr = _get_rapid_ocr()
        res, _ = ocr(str(tmp_p))
        boxes = []
        if res:
            for box, txt, score in res:
                if score is not None and float(score) < 0.42:
                    continue
                xs = [float(pt[0]) for pt in box]
                ys = [float(pt[1]) for pt in box]
                boxes.append({
                    "x_min": min(xs),
                    "x_max": max(xs),
                    "y_min": min(ys),
                    "y_max": max(ys),
                    "yc": (min(ys) + max(ys)) / 2.0,
                    "h": max(max(ys) - min(ys), 8.0),
                    "txt": str(txt).strip(),
                })
        return _group_boxes_to_lines(boxes, uw, uh)
    except Exception:
        return []
    finally:
        try:
            tmp_p.unlink(missing_ok=True)
        except Exception:
            pass


def _trung_lap_mo(cand_clean: str, existing_list: list[str]) -> bool:
    c_norm = re.sub(r"[^a-z0-9]", "", _bo_dau_tieng_viet(cand_clean))
    if not c_norm:
        return True
    for ex in existing_list:
        e_norm = re.sub(r"[^a-z0-9]", "", _bo_dau_tieng_viet(ex))
        if not e_norm:
            continue
        if c_norm == e_norm or c_norm in e_norm or e_norm in c_norm:
            return True
        if difflib.SequenceMatcher(None, c_norm, e_norm).ratio() >= 0.84:
            return True
    return False


def _ocr_vung_anh(crop_img: Image.Image, scale: float = 2.0, is_media: bool = False) -> tuple[list[dict], str]:
    if os.environ.get("RENDER"):
        return [], "Pillow (hình học 3×3 & màu sắc - Cloud Lite)"
    cw, ch = crop_img.size
    if cw < 10 or ch < 10:
        return [], ""
    target_w = max(int(cw * scale), 1200) if cw < 1200 else int(cw * min(scale, 1.8))
    ratio = target_w / max(cw, 1)
    up = crop_img.resize((target_w, max(int(ch * ratio), 24)), Image.Resampling.LANCZOS)
    if ch < 40:
        bg_sample = crop_img.getpixel((min(4, cw - 1), min(4, ch - 1)))
        up = ImageOps.expand(up, border=14, fill=bg_sample)

    easy_items = _ocr_easy_boxes(up, allow_invert_retry=is_media, sharpen=is_media)
    if easy_items:
        return easy_items, "EasyOCR Vietnamese (vi+en)"

    win_vi_items = _ocr_windows_vi_strict(up)
    if win_vi_items:
        win_vi_items.sort(key=lambda x: x["y"])
        return win_vi_items, "Windows Vietnamese OCR (vi)"

    rap_items = _ocr_rapid_crop(up)
    if rap_items:
        rap_items.sort(key=lambda x: x["y"])
        return rap_items, "RapidOCR (Nên cài easyocr: pip install easyocr để đọc chuẩn dấu tiếng Việt)"
    return [], ""


def _lam_sach_chu_ocr(txt: str, is_advertiser: bool = False) -> str:
    t = txt.strip()
    t = re.sub(r"\bID\s*thư\s*viện\s*:\s*\d+\s*", "", t, flags=re.IGNORECASE).strip()
    t = re.sub(r"^(?:X{2,}|x{2,})\s*(?=[A-ZÀ-ỸĐ])", "", t).strip()
    t = re.sub(
        r"^(?:[A-Za-z0-9•·\*\-_=~<>|@]{1,3}\s+)?(?:được\s*tài\s*trợ|du[aoucg]*c?\s*tai\s*tr[a-z]*|sponsored)\s*[@•·\-:|.Cc0O]*\s*",
        "",
        t,
        flags=re.IGNORECASE,
    ).strip()
    t = re.sub(
        r"\s*(?:\.{2,3}\s*)?(?:xem\s*thêm|xem\s*them|ẩn\s*bớt|an\s*bot|see\s*more|see\s*less)\s*$",
        "",
        t,
        flags=re.IGNORECASE,
    ).strip()
    t = re.sub(r"\s+[$€£¥®™©@~^]+$", "", t).strip()
    t = re.sub(r"^(?:[Qq]\s*\d+|\+\d+|[0-9.,KkMm]+)$", "", t).strip()
    t = re.sub(
        r"\s+(?:Thích|Bình luận|Chia sẻ|Like|Comment|Share)(?:\s+(?:Thích|Bình luận|Chia sẻ|Like|Comment|Share))*$",
        "",
        t,
        flags=re.IGNORECASE,
    ).strip()
    t = re.sub(r"\s+[0O]\s+[0OQ]\s+\d+\s+\d+$", "", t).strip()
    if is_advertiser:
        t = re.sub(r"\s+[0OxX✓✔]+$", "", t).strip()
    t = chuan_hoa_chinh_ta_viet(t)
    return t.strip()


def _la_nhan_tai_tro(txt: str) -> bool:
    raw_no_accent = _bo_dau_tieng_viet(txt)
    if re.search(r"(?:^|\b)(?:duoc|duac|dugc|dudc)\s*tai\s*tr[a-z]*\b|\bsponsored\b", raw_no_accent):
        return True
    tl = re.sub(r"[^a-z0-9]", "", raw_no_accent)
    return tl in (
        "duoctaitro", "duactaitro", "duactaitrg", "dugctaitro", "dugctaitrg",
        "dudctaitrg", "dudctaitro", "maduoctaitro", "sponsored",
        "xemthem", "seemore", "anbot", "seeless",
    )


def _la_nut_ui_nho(txt: str) -> bool:
    s = txt.strip()
    if len(s) <= 2 and s.lower() in ("x", "×", "...", "•••", "o", "0", "•", "-", "|", "+"):
        return True
    if re.match(r"^[xX0oO•·.\s]{1,4}$", s):
        return True
    return False


def _mau_giong_nhau(c1: tuple[int, int, int], c2: tuple[int, int, int], tol: int = 16) -> bool:
    return abs(c1[0] - c2[0]) <= tol and abs(c1[1] - c2[1]) <= tol and abs(c1[2] - c2[2]) <= tol


def _la_chu_cta_footer(txt: str) -> bool:
    cta_keywords = (
        "tìm hiểu thêm", "mua ngay", "đăng ký ngay", "đăng ký", "gửi tin nhắn",
        "nhận ưu đãi", "đặt ngay", "đặt lịch ngay", "nhận báo giá", "xem chi tiết",
        "learn more", "shop now", "sign up", "send message", "book now", "get offer",
    )
    norm = _bo_dau_tieng_viet(txt)
    if len(norm) > 28:
        return False
    for kw in cta_keywords:
        kw_n = _bo_dau_tieng_viet(kw)
        if norm == kw_n or difflib.SequenceMatcher(None, norm, kw_n).ratio() >= 0.78:
            return True
    return False


def _phan_tich_hinh_hoc_3x3(rgb: Image.Image) -> dict:
    """Đo ranh giới 3 vùng Facebook (Header+Primary / Media / Footer) — bỏ qua viền ngoài 2% của ảnh chụp."""
    w, h = rgb.size
    sw, sh = 120, 200
    small = rgb.resize((sw, sh), Image.Resampling.NEAREST)
    px = list(small.getdata())

    sample_cols = [
        px[y * sw + x]
        for y in range(4, 15)
        for x in (4, 5, 6, sw - 7, sw - 6, sw - 5)
    ]
    light_votes = sum(
        1 for r, g, b in sample_cols
        if ((r + g + b) / 3.0) >= 232 and (max(r, g, b) - min(r, g, b)) <= 14
    )
    dark_votes = sum(
        1 for r, g, b in sample_cols
        if ((r + g + b) / 3.0) <= 55 and (max(r, g, b) - min(r, g, b)) <= 14
    )

    is_light_feed = light_votes >= int(len(sample_cols) * 0.55)
    is_dark_feed = (not is_light_feed) and (dark_votes >= int(len(sample_cols) * 0.55))
    has_feed_bg = is_light_feed or is_dark_feed
    feed_ref = (255, 255, 255) if is_light_feed else ((36, 37, 38) if is_dark_feed else (255, 255, 255))

    row_feed_ratio = []
    row_footer_bar = []
    row_edge_feed = []
    for y in range(sh):
        feed_cnt = 0
        foot_cnt = 0
        cnt = 0
        for x in range(8, sw - 8):
            r, g, b = px[y * sw + x]
            cnt += 1
            lum = (r + g + b) / 3.0
            sat = max(r, g, b) - min(r, g, b)
            is_footer_tint = (
                (is_light_feed and (232 <= lum <= 247 and sat <= 10))
                or (is_dark_feed and (44 <= lum <= 68 and sat <= 10))
            )
            if is_footer_tint:
                foot_cnt += 1
            if has_feed_bg and _mau_giong_nhau((r, g, b), feed_ref, tol=12) and not (y > int(sh * 0.72) and is_footer_tint):
                feed_cnt += 1

        ef = (
            sum(
                1 for x in (4, 5, 6, sw - 7, sw - 6, sw - 5)
                if has_feed_bg and _mau_giong_nhau(px[y * sw + x], feed_ref, tol=14)
            ) / 6.0
        )
        row_feed_ratio.append(feed_cnt / max(cnt, 1))
        row_footer_bar.append(foot_cnt / max(cnt, 1))
        row_edge_feed.append(ef)

    runs = []
    cur_start = None
    for y in range(3, sh - 3):
        is_footer_bottom = has_feed_bg and (y > int(sh * 0.70)) and (row_footer_bar[y] >= 0.50)
        is_text_on_feed = has_feed_bg and (row_feed_ratio[y] >= 0.52) and (row_edge_feed[y] >= 0.65)
        is_media = (not is_footer_bottom) and (not is_text_on_feed) and (row_feed_ratio[y] < 0.72)
        if is_media:
            if cur_start is None:
                cur_start = y
        else:
            if cur_start is not None:
                runs.append((cur_start, y))
                cur_start = None
    if cur_start is not None:
        runs.append((cur_start, sh - 3))

    merged_runs = []
    for st, en in runs:
        if merged_runs and st - merged_runs[-1][1] <= 1:
            merged_runs[-1] = (merged_runs[-1][0], en)
        else:
            merged_runs.append((st, en))

    valid_runs = [r for r in merged_runs if (r[1] - r[0]) >= int(sh * 0.16)]
    if valid_runs:
        best_run = max(valid_runs, key=lambda r: r[1] - r[0])
        y_media_top = best_run[0] / sh
        y_media_bot = best_run[1] / sh
    else:
        y_media_top = 0.0 if (not has_feed_bg or row_feed_ratio[6] < 0.7) else 0.16
        y_media_bot = 0.90 if has_feed_bg else 1.0

    has_top_fb = has_feed_bg and (y_media_top >= 0.04)

    y_footer_top = y_media_bot
    y_reaction_top = 1.0
    co_footer = False

    bot_idx = int(sh * y_media_bot)
    if has_feed_bg and bot_idx < sh - 3:
        footer_rows = [
            y for y in range(max(bot_idx - 2, int(sh * 0.68)), sh - 2)
            if row_footer_bar[y] >= 0.45
        ]
        cta_btn_rows = 0
        for y in range(max(bot_idx - 2, int(sh * 0.68)), sh - 2):
            btn_px = 0
            for x in range(int(sw * 0.65), sw - 6):
                r, g, b = px[y * sw + x]
                lum = (r + g + b) / 3.0
                sat = max(r, g, b) - min(r, g, b)
                if is_light_feed and (195 <= lum <= 236 and sat <= 12):
                    btn_px += 1
                elif is_dark_feed and (50 <= lum <= 85 and sat <= 12):
                    btn_px += 1
            if btn_px >= int(sw * 0.10):
                cta_btn_rows += 1

        if len(footer_rows) >= 4 or cta_btn_rows >= 4:
            co_footer = True
            f_start = min(footer_rows) if footer_rows else bot_idx
            y_footer_top = min(y_media_bot, f_start / sh)
            y_media_bot = y_footer_top
            if footer_rows:
                y_reaction_top = min(1.0, (max(footer_rows) + 3) / sh)
            else:
                y_reaction_top = min(1.0, y_footer_top + 0.09)
        else:
            y_reaction_top = min(1.0, max(y_media_bot, 0.90))

    media_h = max(h * (y_media_bot - y_media_top), 1.0)
    y_mid_s = int(sh * (y_media_top + y_media_bot) / 2.0)
    left_pad = 0
    right_pad = 0
    if 0 <= y_mid_s < sh:
        c0 = px[y_mid_s * sw + 4]
        if max(c0) - min(c0) <= 15 and (sum(c0) / 3.0 >= 110 or sum(c0) / 3.0 <= 50):
            while left_pad < sw // 3 and sum(abs(px[y_mid_s * sw + left_pad][k] - c0[k]) for k in range(3)) < 18:
                left_pad += 1
            while right_pad < sw // 3 and sum(abs(px[y_mid_s * sw + (sw - 1 - right_pad)][k] - c0[k]) for k in range(3)) < 18:
                right_pad += 1
    eff_w = max(w * (1.0 - (left_pad + right_pad) / sw), w * 0.4)
    ratio = eff_w / media_h

    if 0.86 <= ratio <= 1.16:
        aspect_enum, ti_le_ngan = "1:1 (vuông)", "1:1"
    elif 0.68 <= ratio < 0.86:
        aspect_enum, ti_le_ngan = "4:5 (dọc)", "4:5"
    elif ratio < 0.68:
        aspect_enum, ti_le_ngan = "9:16 (dọc đứng)", "9:16"
    elif ratio > 1.32:
        aspect_enum, ti_le_ngan = "1.91:1 (ngang)", "1.91:1"
    else:
        aspect_enum, ti_le_ngan = "4:5 (dọc)", "4:5"

    m_top_px = max(0, int(h * y_media_top))
    m_bot_px = max(m_top_px + 20, int(h * y_media_bot))
    m_left_px = int(w * (left_pad / sw)) if left_pad > 4 else 0
    m_right_px = w - (int(w * (right_pad / sw)) if right_pad > 4 else 0)
    media_only = rgb.crop((m_left_px, m_top_px, max(m_left_px + 20, m_right_px), m_bot_px))

    ms_w, ms_h = 90, 90
    m_small = media_only.resize((ms_w, ms_h))
    m_px = list(m_small.getdata())

    g_w, g_h = 240, 240
    m_grid_img = media_only.resize((g_w, g_h), Image.Resampling.BILINEAR)
    mg_px = list(m_grid_img.getdata())

    def _la_ranh_ngan(px_rgb: tuple[int, int, int]) -> bool:
        r, g, b = px_rgb
        lum = (r + g + b) / 3.0
        sat = max(r, g, b) - min(r, g, b)
        if lum >= 216 and sat <= 28:
            return True
        if has_feed_bg and _mau_giong_nhau(px_rgb, feed_ref, tol=16):
            return True
        return False

    h_split_rows = [
        y for y in range(12, g_h - 12)
        if sum(1 for x in range(10, g_w - 10) if _la_ranh_ngan(mg_px[y * g_w + x])) / (g_w - 20) > 0.80
    ]
    h_gaps = []
    for y in h_split_rows:
        if not h_gaps or y - h_gaps[-1][-1] > 3:
            h_gaps.append([y])
        else:
            h_gaps[-1].append(y)

    def _dem_ranh_doc(y_from: int, y_to: int) -> int:
        if y_to - y_from < 20:
            return 0
        v_cols = [
            x for x in range(12, g_w - 12)
            if sum(1 for y in range(y_from, y_to) if _la_ranh_ngan(mg_px[y * g_w + x])) / (y_to - y_from) > 0.76
        ]
        gaps = []
        for x in v_cols:
            if not gaps or x - gaps[-1][-1] > 3:
                gaps.append([x])
            else:
                gaps[-1].append(x)
        return len(gaps)

    is_grid_collage = False
    grid_layout = "1_khung"
    so_anh_con = 1

    if len(h_gaps) == 1:
        mid_y = int(sum(h_gaps[0]) / len(h_gaps[0]))
        top_cols = _dem_ranh_doc(10, max(18, mid_y - 4)) + 1
        bot_cols = _dem_ranh_doc(min(g_h - 18, mid_y + 4), g_h - 10) + 1
        if top_cols >= 2 or bot_cols >= 2:
            is_grid_collage = True
            so_anh_con = top_cols + bot_cols
            grid_layout = f"{top_cols}_tren_{bot_cols}_duoi"
    elif len(h_gaps) >= 2:
        cols_mid = _dem_ranh_doc(10, g_h - 10) + 1
        if cols_mid >= 2:
            is_grid_collage = True
            so_anh_con = (len(h_gaps) + 1) * cols_mid
            grid_layout = f"luoi_{len(h_gaps) + 1}x{cols_mid}"
    else:
        cols_only = _dem_ranh_doc(10, g_h - 10) + 1
        if cols_only >= 2:
            is_grid_collage = True
            so_anh_con = cols_only
            grid_layout = f"1_hang_{cols_only}_cot"

    gray = media_only.convert("L").resize((90, 90))
    gpx = list(gray.getdata())
    r_names = ["Trên", "Giữa", "Dưới"]
    c_names = ["Trái", "Giữa", "Phải"]
    scores = {}
    for ri in range(3):
        for ci in range(3):
            v = [
                abs(gpx[y * 90 + x] - gpx[y * 90 + x + 1]) + abs(gpx[y * 90 + x] - gpx[(y + 1) * 90 + x])
                for y in range(ri * 30, (ri + 1) * 30 - 1)
                for x in range(ci * 30, (ci + 1) * 30 - 1)
            ]
            scores[f"{r_names[ri]}-{c_names[ci]}"] = sum(v) / max(len(v), 1)
    best_zone = max(scores, key=scores.get)

    skin_cnt = sum(
        1 for r, g, b in m_px
        if r > 95 and g > 40 and b > 20 and r > g and r > b and abs(r - g) > 15
    )
    has_human = (skin_cnt / max(len(m_px), 1)) > 0.14

    stat = ImageStat.Stat(media_only)
    avg_r, avg_g, avg_b = stat.mean[:3]
    brightness = (avg_r + avg_g + avg_b) / 3.0
    if avg_r > avg_b + 14 and brightness > 105:
        sentiments = ["cheerful", "eager"]
    elif avg_b > avg_r + 12:
        sentiments = ["confident", "educated"]
    elif brightness < 85:
        sentiments = ["fashionable", "proud"]
    else:
        sentiments = ["calm", "confident"]

    quant = media_only.resize((80, 80)).quantize(colors=4).convert("RGB")
    colors_cnt = sorted(quant.getcolors(6400) or [], key=lambda x: -x[0])
    palette_hex = [f"#{r:02X}{g:02X}{b:02X}" for _, (r, g, b) in colors_cnt[:3]]
    if len(palette_hex) < 3:
        palette_hex = ["#FDE68A", "#DC2626", "#1E293B"]

    return {
        "w": w,
        "h": h,
        "has_top_fb": has_top_fb,
        "y_media_top": y_media_top,
        "y_media_bot": y_media_bot,
        "y_footer_top": y_footer_top,
        "y_reaction_top": y_reaction_top,
        "co_footer": co_footer,
        "m_left_px": m_left_px,
        "m_right_px": max(m_left_px + 20, m_right_px),
        "aspect_enum": aspect_enum,
        "ti_le_ngan": ti_le_ngan,
        "is_grid_collage": is_grid_collage,
        "grid_layout": grid_layout,
        "so_anh_con": so_anh_con,
        "best_zone": best_zone,
        "has_human": has_human,
        "sentiments": sentiments,
        "color_palette": palette_hex,
    }


def _hieu_chinh_ranh_gioi_bang_ocr(rgb: Image.Image, geo: dict) -> tuple[dict, list[dict]]:
    full_ocr, _ = _ocr_vung_anh(rgb, scale=1.8, is_media=False)
    if not full_ocr:
        return geo, []

    sponsored_line = None
    see_more_line = None
    footer_anchor_lines = []

    for ln in full_ocr:
        raw_t = ln["txt"]
        norm_t = _bo_dau_tieng_viet(raw_t)
        if ln["y"] < 0.25 and _la_nhan_tai_tro(raw_t):
            sponsored_line = ln
        if 0.08 <= ln["y"] <= 0.65 and any(k in norm_t for k in ("an bot", "xem them", "see less", "see more")):
            see_more_line = ln
        if ln["y"] >= 0.72:
            for it in ln.get("items", []):
                it_clean = _lam_sach_chu_ocr(it["txt"], is_advertiser=False)
                if it["x_min"] >= 0.58 and _la_chu_cta_footer(it_clean):
                    footer_anchor_lines.append(ln)
                    break
                if it["x_max"] <= 0.62 and (
                    it_clean.upper() in _FOOTER_PLATFORM_BADGES
                    or re.match(r"^[A-Za-z0-9\-]+\.[A-Za-z0-9.\-/]{2,}$", it_clean)
                ):
                    footer_anchor_lines.append(ln)
                    break

    if sponsored_line is not None:
        geo["has_top_fb"] = True
        min_media_top = sponsored_line.get("y_max", sponsored_line["y"] + 0.02) + 0.008
        if see_more_line is not None:
            min_media_top = max(min_media_top, see_more_line.get("y_max", see_more_line["y"] + 0.02) + 0.008)
        if geo["y_media_top"] < min_media_top:
            geo["y_media_top"] = min(min_media_top, 0.65)

    if footer_anchor_lines:
        geo["co_footer"] = True
        first_foot_y = min(ln.get("y_min", ln["y"] - 0.015) for ln in footer_anchor_lines) - 0.010
        last_foot_y = max(ln.get("y_max", ln["y"] + 0.015) for ln in footer_anchor_lines) + 0.015
        geo["y_footer_top"] = max(geo["y_media_top"] + 0.15, min(first_foot_y, 0.96))
        geo["y_media_bot"] = min(geo["y_media_bot"], geo["y_footer_top"])
        geo["y_reaction_top"] = min(1.0, max(geo["y_reaction_top"], last_foot_y))

    return geo, full_ocr

def do_khung_media_chinh_xac(img_path: Path) -> dict:
    """Đo tọa độ bbox, kích thước thật (width, height) và tỷ lệ exact_ratio của riêng vùng ảnh/video media."""
    with Image.open(img_path) as im:
        rgb = im.convert("RGB")
        geo = _phan_tich_hinh_hoc_3x3(rgb)
        geo, _ = _hieu_chinh_ranh_gioi_bang_ocr(rgb, geo)
        w, h = geo["w"], geo["h"]
        y1 = max(16, int(h * geo["y_media_top"])) if geo["has_top_fb"] else 0
        y2 = max(y1 + 20, min(int(h * geo["y_media_bot"]), h))
        x1 = int(geo["m_left_px"])
        x2 = max(x1 + 20, int(geo["m_right_px"]))
        mw = max(20, x2 - x1)
        mh = max(20, y2 - y1)
        exact_ratio = round(mw / mh, 4)
        return {
            "bbox": [x1, y1, x2, y2],
            "width": mw,
            "height": mh,
            "exact_ratio": exact_ratio,
            "aspect_enum": geo["aspect_enum"],
            "is_grid_collage": geo["is_grid_collage"],
            "grid_layout": geo.get("grid_layout", "1_khung"),
            "so_anh_con": int(geo.get("so_anh_con", 1)),
            "best_zone": geo["best_zone"],
        }

def tim_anh_theo_ma(base_dir: Path, qc_id: str) -> Path | None:
    exts = (".png", ".jpg", ".jpeg", ".webp")
    if qc_id:
        for folder in (base_dir / "anh_test", base_dir / "dung_lai" / qc_id):
            if folder.exists():
                for f in folder.iterdir():
                    if f.is_file() and f.suffix.lower() in exts and (
                        f.stem.lower() == qc_id.lower() or f.stem.lower() == "anh_goc"
                    ):
                        return f
    anh_dir = base_dir / "anh_test"
    if anh_dir.exists():
        imgs = [f for f in anh_dir.iterdir() if f.is_file() and f.suffix.lower() in exts]
        if imgs:
            return max(imgs, key=lambda p: p.stat().st_mtime)
    return None


def _trich_xuat_top_va_primary(top_ocr: list[dict]) -> tuple[str, list[str], str]:
    advertiser = "Trang quảng cáo"
    p_lines = []
    pt_truncated = "Không"

    filtered = []
    sponsored_y = None
    for ln in top_ocr:
        raw_t = ln["txt"]
        if any(k in _bo_dau_tieng_viet(raw_t) for k in ("xem them", "see more", "an bot", "see less")):
            pt_truncated = "Có"
        kept_items = [
            it["txt"] for it in ln.get("items", [])
            if not (it["x_min"] > 0.78 and _la_nut_ui_nho(it["txt"]))
        ]
        line_str = " ".join(kept_items).strip() if kept_items else raw_t
        if _la_nhan_tai_tro(line_str):
            sponsored_y = ln["y"]
            continue
        if re.search(r"được\s*tài\s*trợ|du[aoucg]*c?\s*tai\s*tr|sponsored", line_str, flags=re.I):
            sponsored_y = ln["y"]
        c = _lam_sach_chu_ocr(line_str, is_advertiser=False)
        if not c or _la_nhan_tai_tro(c) or _la_nut_ui_nho(c):
            continue
        filtered.append((ln["y"], ln["x_min"], ln.get("items", []), c))

    if sponsored_y is not None:
        above_cands = []
        for y, x_min, items, t in filtered:
            if y < sponsored_y - 0.004:
                non_avatar_items = [it["txt"] for it in items if it["x_min"] >= 0.115]
                cand_adv = _lam_sach_chu_ocr(" ".join(non_avatar_items), is_advertiser=True) if non_avatar_items else _lam_sach_chu_ocr(t, is_advertiser=True)
                if cand_adv:
                    above_cands.append(cand_adv)
        below = [t for y, _, _, t in filtered if y >= sponsored_y - 0.004]
        if above_cands:
            advertiser = above_cands[0]
        p_lines = below
    else:
        for idx_t, (_, _, _, t) in enumerate(filtered):
            if idx_t == 0 and len(t) <= 55 and "http" not in t.lower():
                advertiser = _lam_sach_chu_ocr(t, is_advertiser=True) or t
            else:
                p_lines.append(t)

    return advertiser, p_lines, pt_truncated


def _trich_xuat_footer(footer_ocr: list[dict]) -> tuple[str | None, str | None, str | None, str | None]:
    cta_keywords = (
        "tìm hiểu thêm", "mua ngay", "đăng ký ngay", "đăng ký", "gửi tin nhắn",
        "nhận ưu đãi", "đặt ngay", "đặt lịch ngay", "nhận báo giá", "xem chi tiết",
        "learn more", "shop now", "sign up", "send message", "book now", "get offer",
    )
    d_link, h_line, desc_txt, cta_txt = None, None, None, None
    left_parts = []
    right_parts = []

    for ln in footer_ocr:
        left_items = []
        r_items = []
        for it in ln.get("items", []):
            if it["x_min"] >= 0.62:
                r_items.append(it["txt"])
            else:
                left_items.append(it["txt"])

        if r_items:
            r_clean = _lam_sach_chu_ocr(" ".join(r_items), is_advertiser=False)
            if r_clean and not _la_nut_ui_nho(r_clean):
                right_parts.append(r_clean)

        if left_items:
            l_clean = _lam_sach_chu_ocr(" ".join(left_items), is_advertiser=False)
            if not l_clean or _la_nut_ui_nho(l_clean):
                continue
            ltl = l_clean.lower()
            ltl_nospace = re.sub(r"\s+", "", _bo_dau_tieng_viet(l_clean))
            matched_cta = False
            for k in cta_keywords:
                k_nospace = re.sub(r"\s+", "", _bo_dau_tieng_viet(k))
                if ltl == k or ltl_nospace == k_nospace:
                    cta_txt = k.title() if ltl_nospace == k_nospace and ltl != k else l_clean
                    matched_cta = True
                    break
                elif ltl.endswith(k):
                    cta_txt = l_clean[-len(k):].strip()
                    rem = l_clean[:-len(k)].strip()
                    if rem:
                        left_parts.append(rem)
                    matched_cta = True
                    break
                elif ltl_nospace.endswith(k_nospace) and len(ltl_nospace) > len(k_nospace) + 3:
                    cta_txt = k.title()
                    rem = re.sub(r"\s*\S+$", "", l_clean).strip()
                    if rem:
                        left_parts.append(rem)
                    matched_cta = True
                    break
            if matched_cta:
                continue

            if (
                l_clean.upper() in _FOOTER_PLATFORM_BADGES
                or (re.match(r"^[A-Za-z0-9\-]+\.[A-Za-z0-9.\-/]{2,}$", l_clean) and " " not in l_clean)
            ):
                d_link = l_clean.upper()
            else:
                left_parts.append(l_clean)

    if right_parts and not cta_txt:
        cand_cta = " ".join(right_parts).strip()
        cand_no_accent = _bo_dau_tieng_viet(cand_cta)
        best_kw = None
        for kw in cta_keywords:
            if difflib.SequenceMatcher(None, cand_no_accent, _bo_dau_tieng_viet(kw)).ratio() >= 0.72:
                best_kw = kw.title() if kw.islower() else kw
                break
        cta_txt = best_kw or cand_cta

    if left_parts:
        h_line = left_parts[0]
        if len(left_parts) > 1:
            desc_txt = " ".join(left_parts[1:])

    return d_link, h_line, desc_txt, cta_txt


def phan_tich_anh_rule(img_path: Path, qc_id: str, out_json: Path, schema_mau: dict | None = None) -> tuple[dict, str]:
    with Image.open(img_path) as im:
        rgb = im.convert("RGB")
        geo = _phan_tich_hinh_hoc_3x3(rgb)
        geo, _ = _hieu_chinh_ranh_gioi_bang_ocr(rgb, geo)

        w, h = geo["w"], geo["h"]
        y_top_px = max(16, int(h * geo["y_media_top"])) if geo["has_top_fb"] else 0
        y_bot_px = max(y_top_px + 20, min(int(h * geo["y_media_bot"]), h))
        y_foot_px = max(y_bot_px, min(int(h * geo["y_footer_top"]), h))
        y_react_px = max(y_foot_px + 10, min(int(h * geo["y_reaction_top"]), h))

        top_crop = rgb.crop((0, 0, w, y_top_px)) if geo["has_top_fb"] else None
        media_crop = rgb.crop((geo["m_left_px"], y_top_px, geo["m_right_px"], y_bot_px))
        footer_crop = rgb.crop((0, max(0, y_foot_px - 2), w, min(h, y_react_px + 4))) if geo["co_footer"] else None

    top_ocr, eng1 = _ocr_vung_anh(top_crop, scale=2.4, is_media=False) if top_crop is not None else ([], "")
    media_ocr, eng2 = _ocr_vung_anh(media_crop, scale=2.0, is_media=True)
    footer_ocr, eng3 = _ocr_vung_anh(footer_crop, scale=2.5, is_media=False) if footer_crop is not None else ([], "")
    ocr_engine = eng1 or eng2 or eng3 or "Pillow (hình học, lưới 3×3 & màu sắc)"

    advertiser, p_lines, pt_truncated = _trich_xuat_top_va_primary(top_ocr)

    if not geo.get("is_grid_collage"):
        for ln in media_ocr:
            if ln["y"] >= 0.55 and ln["x_min"] >= 0.55 and re.match(r"^\+\d{1,2}$", ln["txt"].strip()):
                geo["is_grid_collage"] = True
                geo["grid_layout"] = "1_tren_3_duoi"
                geo["so_anh_con"] = 4
                break

    media_sorted = sorted(media_ocr, key=lambda ln: (-round(ln.get("h", 0.04), 2), ln["y"]))
    img_lines = []
    for ln in media_sorted:
        raw_t = ln["txt"]
        if _la_nhan_tai_tro(raw_t):
            continue
        c = _lam_sach_chu_ocr(raw_t, is_advertiser=False)
        if c and len(c) >= 2 and not _la_nut_ui_nho(c) and not _trung_lap_mo(c, img_lines):
            img_lines.append(c)

    d_link, h_line, desc_txt, cta_txt = (
        _trich_xuat_footer(footer_ocr) if (geo["co_footer"] and footer_ocr) else (None, None, None, None)
    )

    text_in_image = " | ".join(img_lines).strip() or None
    if not geo["has_top_fb"] and not p_lines:
        primary_text = None
    else:
        primary_text = (
            " ".join(p_lines).strip()
            or ((text_in_image[:180]) if text_in_image else f"Quảng cáo {qc_id} ({w}x{h}px, {geo['aspect_enum']}).")
        )

    if not d_link:
        m_dom = re.search(
            r"\b([A-Za-z0-9\-]+\.(?:com\.vn|edu\.vn|gov\.vn|vn|com|net|org|io))\b",
            f"{primary_text or ''} {desc_txt or ''}",
            flags=re.IGNORECASE,
        )
        if m_dom:
            d_link = m_dom.group(1).upper()

    if advertiser == "Trang quảng cáo" and img_lines:
        short_cands = [seg for seg in reversed(img_lines) if 2 <= len(seg) <= 32 and not any(ch.isdigit() for ch in seg)]
        if short_cands:
            advertiser = short_cands[0]

    full_text = _bo_dau_tieng_viet(
        f"{advertiser} {primary_text or ''} {text_in_image or ''} {h_line or ''} {desc_txt or ''}"
    )

    if any(k in full_text for k in ("dau truong chan ly", "lien minh", "toc chien", "tro choi dien tu", "game", "lucky draw")):
        topic = "game"
    elif any(k in full_text for k in ("pizza", "nha hang", "ga ran", "burger", "buffet", "quan an")):
        topic = "restaurant"
    elif any(k in full_text for k in ("nhan", "trang suc", "cau hon", "kim cuong", "jewelry", "vong tay")):
        topic = "shopping"
    elif any(k in full_text for k in ("ao", "vay", "giay", "tui", "thoi trang", "quan", "vest", "dam")):
        topic = "clothing"
    elif any(k in full_text for k in ("hoc", "ielts", "khoa", "dao tao", "hoc bong", "sinh vien", "giao vien", "tieng anh", "tuyen sinh")):
        topic = "education"
    elif any(k in full_text for k in ("nha khoa", "rang", "kham", "suc khoe", "benh vien", "y te", "bac si")):
        topic = "healthcare"
    elif any(k in full_text for k in ("tra sua", "ca phe", "coffee", "tra dao")):
        topic = "coffee"
    elif any(k in full_text for k in ("xuc xich", "ponnie", "thit", "gio", "cha", "nuoc mam", "hat nem", "phomat", "mozzarella", "sua tuoi", "th true", "bo lat", "yogurt", "sua chua")):
        topic = "seasoning"
    elif any(k in full_text for k in ("my pham", "da", "son", "kem", "spa", "duong", "serum")):
        topic = "beauty"
    elif any(k in full_text for k in ("dien thoai", "iphone", "laptop", "phan mem", "cong nghe", "may tinh")):
        topic = "electronics"
    elif any(k in full_text for k in ("dem nhac", "su kien", "concert", "ve ", "dan tri", "bao ")):
        topic = "media"
    elif any(k in full_text for k in ("vay", "the tin dung", "bao hiem", "dau tu", "lai suat", "ngan hang")):
        topic = "financial"
    else:
        topic = "other_service"

    sentiments = list(geo["sentiments"])
    if topic == "shopping" or "cau hon" in full_text or "ban doi" in full_text or "yeu thuong" in full_text:
        sentiments = ["loving", "cheerful"]
    elif any(k in full_text for k in ("trung", "giai dac biet", "lucky draw", "110 trieu", "iphone")):
        sentiments = ["amazed", "eager"]

    l1_strats = ["Literal"]
    if geo["is_grid_collage"]:
        l1_strats = ["Contrast", "Literal"]
    elif geo["has_human"]:
        l1_strats = ["Human", "Literal"]
    elif text_in_image and len(text_in_image) > 45:
        l1_strats = ["Contrast", "Literal"]

    l2_overall = []
    if any(k in full_text for k in ("%", "giam", "ho tro", "tang", "mien phi", "uu dai", "hoc bong", "suat", "deal", "trieu", "000")):
        l2_overall.append("Concreteness")
    if any(k in full_text for k in ("tang", "mien phi", "qua", "trung", "lucky draw", "mua 1", "e-coupon", "coupon")):
        l2_overall.append("Reciprocity")
    if any(k in full_text for k in ("idp", "uy tin", "doi tac", "chuan", "bao", "tien phong", "cam ket", "chinh hang")):
        l2_overall.append("Authority")
    if any(k in full_text for k in ("toi da", "het nam", "kip thoi", "gioi han", "ngay", "duy nhat", "chi con", "co han", "12/12", "13.12")):
        l2_overall.append("Scarcity")
    if any(k in full_text for k in ("ngon", "vui", "gia dinh", "yeu", "ban doi", "cau hon", "giai dac biet")):
        l2_overall.append("Eager")
    if not l2_overall:
        l2_overall = ["Trustworthiness", "Concreteness"]
    l2_overall = l2_overall[:3]

    by_field = {
        "primary_text": {
            "status": "labeled" if primary_text else "not_visible",
            "strategies": l2_overall[:2] if primary_text else [],
        },
        "headline": {
            "status": "labeled" if h_line else "not_visible",
            "strategies": [l2_overall[0]] if h_line else [],
        },
        "description": {
            "status": "labeled" if desc_txt else "not_visible",
            "strategies": ["Trustworthiness"] if desc_txt else [],
        },
        "image": {
            "status": "labeled" if (text_in_image or geo["has_human"] or geo["is_grid_collage"]) else "none",
            "strategies": l2_overall[:2],
        },
    }

    if geo["is_grid_collage"]:
        layout_type = "Chia đôi / so sánh / lưới nhiều mục"
        text_ratio = "<20%" if (not text_in_image or len(text_in_image) < 35) else "20-50%"
    elif geo["has_human"]:
        layout_type = "Người cầm hoặc dùng sản phẩm"
        text_ratio = "20-50%" if text_in_image else "<20%"
    elif text_in_image and len(text_in_image) > 120:
        layout_type = "Chữ là chủ đạo"
        text_ratio = ">50%"
    elif text_in_image and len(text_in_image) > 20:
        layout_type = "Ảnh nền toàn khung, chữ phủ lên"
        text_ratio = "20-50%"
    elif text_in_image:
        layout_type = "Sản phẩm ở trung tâm"
        text_ratio = "<20%"
    else:
        layout_type = "Sản phẩm ở trung tâm"
        text_ratio = "Không có chữ"

    pt_len_cnt = len(primary_text or "")
    pt_len_enum = "Ngắn (<3 dòng)" if pt_len_cnt < 120 else ("Trung bình (3-5 dòng)" if pt_len_cnt < 260 else "Dài (>5 dòng)")

    promise_types = []
    if "hoc bong" in full_text:
        promise_types.append("Học bổng / ưu đãi tổ chức")
    if "%" in full_text or "giam" in full_text or "ho tro" in full_text or "chiet khau" in full_text:
        promise_types.append("Giảm giá theo %")
    if any(k in full_text for k in ("tang", "mua 1", "trung", "lucky draw", "giai thuong", "phan qua", "giai dac biet", "e-coupon")):
        promise_types.append("Mua 1 tặng 1 / tặng kèm")
    if "freeship" in full_text or "mien phi van chuyen" in full_text:
        promise_types.append("Miễn phí vận chuyển")
    elif "mien phi" in full_text or "dung thu" in full_text:
        promise_types.append("Dùng thử / miễn phí")
    if any(k in full_text for k in ("uu dai", "voucher", "deal", "gia dac biet", "chi tu")):
        promise_types.append("Giá đặc biệt / bảng giá")
    has_offer = len(promise_types) > 0
    if not has_offer:
        promise_types = [M.NO_OFFER]

    m_pct = re.search(r"(\d+\s*%|1\.\d+\s*suat|[0-9.,]+\s*(?:trieu|tr|vnd|dong|đ|k\b))", full_text, re.IGNORECASE)
    price_str = m_pct.group(1) if m_pct else None
    promise_text = (
        (text_in_image.split("|")[0].strip() if text_in_image else (h_line or (primary_text or "")[:110]))
        if has_offer
        else None
    )

    conditions = []
    if has_offer:
        if any(k in full_text for k in ("het nam", "thang", "thoi diem", "hom nay", "kip thoi", "tuan", "thu ", "ngay", "thoi gian", "12/12", "13.12")):
            conditions.append("Thời gian")
        if any(k in full_text for k in ("suat", "toi da", "so luong", "phan qua", "gioi han", "co han")):
            conditions.append("Số lượng")
        if any(k in full_text for k in ("hoa don tu", "don tu", "toi thieu")):
            conditions.append("Mức tối thiểu mua")
        if any(k in full_text for k in ("doi tuong", "hoc sinh", "sinh vien", "nguoi di lam", "uu tien", "so huu ve", "hang ve", "tham gia", "khach hang")):
            conditions.append("Đối tượng / điều kiện tham gia")
        if not conditions:
            conditions = ["Không thấy điều kiện"]
    else:
        conditions = [M.NA_COND]

    channels = []
    if cta_txt:
        channels.append("Nút CTA")
    if d_link or any(k in full_text for k in ("link", "website", ".vn", ".com", "http", "me-qr")):
        channels.append("Website")
    if any(k in full_text for k in ("hotline", "1900", "1800")):
        channels.append("Hotline")
    if any(k in full_text for k in ("nhan tin", "inbox", "zalo", "messenger")):
        channels.append("Nhắn tin")
    if not channels:
        channels = ["Không thấy"]

    completeness = (
        M.NA_COND
        if not has_offer
        else (
            "Đủ"
            if (conditions[0] != "Không thấy điều kiện" and channels[0] != "Không thấy")
            else "Thiếu 1 phần"
        )
    )

    data = {
        "schema_version": M.SCHEMA_VERSION,
        "id": qc_id,
        "status": "draft",
        "split": "test",
        "meta": {
            "advertiser": advertiser,
            "language": "vi",
            "library_id": None,
            "start_date": None,
            "che_do": "rule_offline",
            "cong_cu_doc": ocr_engine,
            "kich_thuoc_anh": f"{w}x{h}",
        },
        "creative": {
            "image_file": img_path.name,
            "primary_text": primary_text,
            "headline": h_line,
            "description": desc_txt,
            "cta": cta_txt,
            "display_link": d_link,
            "text_in_image": text_in_image,
            "notes": f"Trích xuất offline bằng {ocr_engine}",
        },
        "layer1": {
            "topic": topic,
            "sentiments": sentiments,
            "strategies": l1_strats,
            "symbolism": [],
            "action_reason": {
                "action": cta_txt or f"Khám phá sản phẩm / ưu đãi từ {advertiser}",
                "reason": promise_text or (text_in_image[:100] if text_in_image else "Hình ảnh trực quan, nổi bật chủ đề"),
            },
        },
        "layer2": {
            "overall": l2_overall,
            "by_field": by_field,
            "hard_pairs": None,
            "missing_label": False,
            "wanted_label": None,
            "evidence": (text_in_image or primary_text or "")[:160] or None,
            "notes": f"Phân tích rule offline ({ocr_engine})",
        },
        "layer3": {
            "format": "Nhiều ảnh (Album)" if geo.get("so_anh_con", 1) > 1 else "Ảnh đơn",
            "grid_layout": geo.get("grid_layout", "1_khung"),
            "so_anh_con": int(geo.get("so_anh_con", 1)),
            "aspect_ratio": geo["aspect_enum"],
            "kich_thuoc_media": {
                "bbox": [geo["m_left_px"], y_top_px, geo["m_right_px"], y_bot_px],
                "width": max(20, geo["m_right_px"] - geo["m_left_px"]),
                "height": max(20, y_bot_px - y_top_px),
                "exact_ratio": round(max(20, geo["m_right_px"] - geo["m_left_px"]) / max(20, y_bot_px - y_top_px), 4),
            },
            "layout_type": layout_type,
            "visual_style": f"Bố cục {layout_type.lower()} với bảng màu chủ đạo {', '.join(geo['color_palette'])}",
            "color_palette": geo["color_palette"],
            "components": {
                "logo": True,
                "product": True,
                "human": geo["has_human"],
                "overlay_text": bool(text_in_image),
            },
            "positions": {
                "logo": "Trên-Trái",
                "product": geo["best_zone"],
                "text_block": "Trên-Giữa" if text_in_image else "Không có",
            },
            "focal_element": (
                "Lưới nhiều góc nhìn sản phẩm"
                if geo["is_grid_collage"]
                else ("Người dùng / sản phẩm nổi bật" if geo["has_human"] else "Khối tiêu đề & sản phẩm trung tâm")
            ),
            "text_ratio": text_ratio,
            "text_fields": {
                "primary": {
                    "role": ("Nêu offer" if has_offer else "Kể chuyện / giới thiệu") if primary_text else "Không thấy",
                    "length": pt_len_enum,
                    "truncated": pt_truncated,
                },
                "headline": {"role": ("Nêu offer" if has_offer else "Mô tả tính năng") if h_line else "Không thấy"},
                "description": {"role": "Mô tả tính năng" if desc_txt else "Không thấy"},
            },
            "notes": f"Tỷ lệ khung {geo['ti_le_ngan']}, trọng tâm {geo['best_zone']}",
        },
        "layer4": {
            "has_offer": has_offer,
            "promise_types": promise_types[:3],
            "promise_text": promise_text,
            "price": price_str,
            "conditions": conditions[:2],
            "conditions_text": "Áp dụng theo điều kiện nêu trên bài quảng cáo" if has_offer else None,
            "how_to_get": {
                "channels": channels[:2],
                "cta_text": cta_txt,
                "link": d_link,
            },
            "completeness": completeness,
            "evidence": (h_line or primary_text or text_in_image or "")[:140] or None,
            "notes": "Trích xuất tự động từ OCR tiếng Việt đa vùng + hình học",
        },
    }

    data = M.dam_bao_nhat_quan_4_lop(data)

    schema_obj = schema_mau
    if schema_obj is None and (ROOT / "schema_quang_cao_v1.json").exists():
        schema_obj = json.loads((ROOT / "schema_quang_cao_v1.json").read_text(encoding="utf-8"))
    if schema_obj is not None:
        errs = []
        kt.validate(data, schema_obj, data["id"], errs)
        r_err, _ = kt.check_rules(data)
        if errs or r_err:
            data["creative"]["notes"] = (data["creative"]["notes"] or "") + f" | Cảnh báo schema: {len(errs + r_err)}"

    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    msg = f"[1/3] Đã mổ xẻ ảnh offline ({ocr_engine}): Trang='{advertiser}' | Chủ đề={topic} | {geo['aspect_enum']}."
    return data, msg


def _trich_thong_tin_san_pham_moi(sp_text: str) -> dict:
    s = (sp_text or "").strip()
    parts = [p.strip() for p in re.split(r"[,;\n]+", s) if p.strip()]
    ten = parts[0] if parts else "Thương hiệu Phiên Bản Mới"
    chi_tiet = ", ".join(parts[1:]) if len(parts) > 1 else ""

    m_web = re.search(r"([a-zA-Z0-9\-]+\.(?:vn|com\.vn|com|net|io|org))", s, flags=re.I)
    website = m_web.group(1).upper() if m_web else None

    m_phone = re.search(r"((?:1900|1800)\s*\d{4}|0\d{2,3}[\s.\-]?\d{3}[\s.\-]?\d{3,4})", s)
    hotline = m_phone.group(1).strip() if m_phone else None

    slug = re.sub(r"[^a-z0-9]+", "", _bo_dau_tieng_viet(ten))[:18] or "sanphammoi"
    return {
        "ten": ten,
        "chi_tiet": chi_tiet,
        "website": website,
        "hotline": hotline,
        "slug_link": f"{slug.upper()}.VN",
    }


def _dieu_chinh_do_dai_tu(text: str, target_words: int, bo_sung: str = "") -> str:
    if not text or target_words <= 0:
        return text
    words = text.split()
    if len(words) < int(target_words * 0.72) and bo_sung:
        words = (text + " " + bo_sung).split()
    max_w = max(int(target_words * 1.25), target_words + 4)
    if len(words) > max_w:
        trimmed = " ".join(words[:max_w]).rstrip(",;:-")
        if not trimmed.endswith((".", "!", "?")):
            trimmed += "."
        return trimmed
    return " ".join(words)


def _cum_offer_theo_loai(promise_types: list[str]) -> str:
    """Sinh cụm từ ưu đãi khớp đúng loại promise_types của Lớp 4 gốc để đối chiếu ngược không bị lệch."""
    parts = []
    for p in promise_types:
        if "Mua 1 tặng 1" in p:
            parts.append("mua 1 tặng 1 và tặng kèm quà độc quyền")
        elif "Giảm giá theo %" in p:
            parts.append("giảm ngay 20% trực tiếp")
        elif "Giảm giá số tiền" in p:
            parts.append("giảm ngay 100.000đ")
        elif "Miễn phí vận chuyển" in p:
            parts.append("miễn phí vận chuyển toàn quốc")
        elif "Dùng thử" in p:
            parts.append("trải nghiệm dùng thử miễn phí")
        elif "Học bổng" in p:
            parts.append("suất học bổng hỗ trợ đặc biệt")
        elif "Giá đặc biệt" in p:
            parts.append("bảng giá ưu đãi đặc biệt")
    return ", ".join(parts) if parts else "ưu đãi đặc biệt dành riêng đợt ra mắt"


def _cum_cam_xuc_lop1(sentiments: list[str]) -> str:
    """Bám sát sắc thái cảm xúc Lớp 1 của mẫu gốc."""
    s_set = set(sentiments or [])
    if "loving" in s_set:
        return "trọn vẹn yêu thương, gắn kết khoảnh khắc đáng nhớ bên người thương"
    if "cheerful" in s_set:
        return "niềm vui rộn ràng, tươi mới tràn đầy năng lượng"
    if "amazed" in s_set or "eager" in s_set:
        return "cơ hội bùng nổ đầy hào hứng đáng mong chờ"
    if "fashionable" in s_set:
        return "dấu ấn thời thượng, sang trọng và tinh tế"
    return "tiêu chuẩn chất lượng chuẩn mực và đáng tin cậy"


def dung_lai_offline_rule(moxe_json_path: Path, out_dir: Path, san_pham_moi: str = "") -> str:
    """Dựng lại bo_khung.json + quang_cao_moi.json + SVG + prompt đồng bộ chặt chẽ với 4 lớp gốc."""
    data = json.loads(moxe_json_path.read_text(encoding="utf-8"))
    data = M.dam_bao_nhat_quan_4_lop(data)
    qc_id = str(data.get("id") or out_dir.name)
    l1 = data.get("layer1") or {}
    l2 = data.get("layer2") or {}
    l3 = data.get("layer3") or {}
    l4 = data.get("layer4") or {}

    bo_khung = M.trich_bo_khung_chuan(data)
    bo_khung["lop3"]["dang"] = l3.get("format") or "Ảnh đơn"
    bo_khung["lop3"]["kieu_luoi_anh"] = l3.get("grid_layout") or "1_khung"
    bo_khung["lop3"]["so_anh_con"] = int(l3.get("so_anh_con") or 1)
    if l3.get("kich_thuoc_media"):
        bo_khung["lop3"]["kich_thuoc_media"] = l3["kich_thuoc_media"]
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "bo_khung.json").write_text(json.dumps(bo_khung, ensure_ascii=False, indent=2), encoding="utf-8")

    pos3 = l3.get("positions") or {}
    palette = l3.get("color_palette") or ["#1E3A8A", "#0F172A", "#F59E0B"]
    o_chu_cfg = bo_khung["lop3"]["o_chu"]

    sp = san_pham_moi.strip()
    giu_nganh_goc = (not sp) or sp.startswith("Giữ đúng sản phẩm")
    adv_goc = _lam_sach_chu_ocr((data.get("meta") or {}).get("advertiser") or "", is_advertiser=True)
    topic = l1.get("topic") or "other_service"
    sentiments_goc = l1.get("sentiments") or ["confident"]
    promise_types_goc = l4.get("promise_types") or []

    has_pt = o_chu_cfg["primary_text"]["co_hien_thi"]
    has_cta = o_chu_cfg["cta"]["co_hien_thi"]
    has_head = o_chu_cfg["headline"]["co_hien_thi"]
    has_desc = o_chu_cfg["description"]["co_hien_thi"]
    has_link = o_chu_cfg["display_link"]["co_hien_thi"]
    has_img_txt = o_chu_cfg["text_in_image"]["co_hien_thi"]
    has_offer = bool(l4.get("has_offer", False))

    if giu_nganh_goc:
        ten_sp = "Thương Hiệu Mới"
        chi_tiet_moi = "Bộ sưu tập & giải pháp thế hệ mới thiết kế tối ưu cho trải nghiệm thực tế"
        new_link = "THUONGHIEUMOI.VN" if has_link else None
        hotline_moi = None
    else:
        parsed_sp = _trich_thong_tin_san_pham_moi(sp)
        ten_sp = parsed_sp["ten"]
        chi_tiet_moi = parsed_sp["chi_tiet"] or f"Trải nghiệm chất lượng mới từ {ten_sp}"
        new_link = (parsed_sp["website"] or parsed_sp["slug_link"]) if has_link else None
        hotline_moi = parsed_sp["hotline"]

    kenh_list = bo_khung["lop4"]["kenh_nhan"]
    if has_cta:
        if "Nhắn tin" in kenh_list:
            new_cta = "Gửi tin nhắn"
        elif "Website" in kenh_list:
            new_cta = "Tìm hiểu thêm"
        else:
            new_cta = "Đặt hàng ngay" if has_offer else "Xem chi tiết"
    else:
        new_cta = None

    dk_list = [x for x in (l4.get("conditions") or []) if "Không" not in x]
    dk_natural = (
        "Áp dụng duy nhất trong tuần lễ mở bán giới hạn"
        if "Thời gian" in dk_list
        else ("Số lượng suất ưu đãi có hạn cho khách hàng đăng ký sớm" if "Số lượng" in dk_list else "Số lượng ưu đãi giới hạn trong đợt ra mắt")
    )
    offer_phrase = _cum_offer_theo_loai(promise_types_goc)
    emotion_phrase = _cum_cam_xuc_lop1(sentiments_goc)

    if has_pt:
        target_pt_words = max(o_chu_cfg["primary_text"]["so_tu_muc_tieu"], 14)
        if has_offer:
            extra_contact = f" Liên hệ hotline {hotline_moi}." if hotline_moi else ""
            raw_pt = (
                f"Cùng {ten_sp} lan tỏa {emotion_phrase}: {chi_tiet_moi}, "
                f"áp dụng chương trình {offer_phrase}. {dk_natural}.{extra_contact}"
            )
            bo_sung_pt = f"Thiết kế chỉn chu từ {ten_sp} mang đến trải nghiệm hài lòng trong từng chi tiết."
        else:
            raw_pt = (
                f"Cùng {ten_sp} lan tỏa {emotion_phrase} — {chi_tiet_moi}, "
                f"hoàn thiện tinh xảo cho từng khoảnh khắc mỗi ngày."
            )
            bo_sung_pt = f"Bộ sưu tập mới từ {ten_sp} sẵn sàng đồng hành cùng phong cách của bạn."
        new_primary = _dieu_chinh_do_dai_tu(raw_pt, target_pt_words, bo_sung_pt)
    else:
        new_primary = None

    if has_head:
        target_hl_words = max(o_chu_cfg["headline"]["so_tu_muc_tieu"], 4)
        if has_offer:
            short_offer_hl = "Tặng quà kèm ưu đãi" if any("Mua 1 tặng 1" in x for x in promise_types_goc) else "Ưu đãi giới hạn"
            raw_hl = f"{ten_sp} — {short_offer_hl}"
        else:
            raw_hl = f"{ten_sp} — Phiên bản mới"
        new_headline = _dieu_chinh_do_dai_tu(raw_hl, target_hl_words, "Khám phá ngay")[:64]
    else:
        new_headline = None

    if has_desc:
        target_ds_words = max(o_chu_cfg["description"]["so_tu_muc_tieu"], 6)
        raw_ds = (
            f"{dk_natural} · Xem chi tiết tại {new_link or ten_sp}"
            if has_offer
            else f"Thông tin chính thức mới nhất từ {ten_sp}"
        )
        new_desc = _dieu_chinh_do_dai_tu(raw_ds, target_ds_words, "Chính hãng toàn quốc")[:120]
    else:
        new_desc = None

    if has_img_txt:
        so_doan_img = max(o_chu_cfg["text_in_image"]["so_doan_muc_tieu"], 1)
        badge_offer = (
            "TẶNG QUÀ ĐỘC QUYỀN"
            if any("Mua 1 tặng 1" in x for x in promise_types_goc)
            else ("GIẢM NGAY 20%" if any("Giảm giá" in x for x in promise_types_goc) else "ƯU ĐÃI ĐẶC BIỆT")
        )
        pool_img = [
            ten_sp.upper()[:24],
            badge_offer if has_offer else "BỘ SƯU TẬP MỚI",
            "SỐ LƯỢNG CÓ HẠN" if has_offer else "THIẾT KẾ TINH XẢO",
            new_link or "XEM CHI TIẾT",
            "PHIÊN BẢN GIỚI HẠN",
        ]
        new_text_img = []
        for cand in pool_img:
            if cand and not _trung_lap_mo(cand, new_text_img):
                new_text_img.append(cand)
            if len(new_text_img) >= so_doan_img:
                break
    else:
        new_text_img = []

    chu_the_clean = f"Sản phẩm & bộ nhận diện mới của {ten_sp}"
    qc_moi = {
        "id": f"{qc_id}_moi",
        "nguon_goc": qc_id,
        "che_do": "rule_offline",
        "meta": {"advertiser": ten_sp},
        "creative": {
            "primary_text": new_primary,
            "headline": new_headline,
            "description": new_desc,
            "cta": new_cta,
            "display_link": new_link,
            "text_in_image": new_text_img,
        },
        "image_brief": {
            "chu_the": chu_the_clean,
            "boi_canh": (
                f"Thiết kế ảnh quảng cáo hoàn toàn mới theo đúng bố cục '{l3.get('layout_type', 'Sản phẩm ở trung tâm')}', "
                f"trọng tâm tại {pos3.get('product', 'Giữa-Giữa')}, giữ nguyên cấu trúc 4 lớp gốc"
            ),
            "bang_mau": ", ".join(palette[:3]),
        },
        "noi_dung_offer": {
            "hua_gi": offer_phrase if has_offer else None,
            "dieu_kien": dk_natural if has_offer else None,
            "cach_nhan": ", ".join(kenh_list),
        },
        "bang_chung": {k: "Thể hiện theo đúng bộ khung 4 lớp gốc" for k in (l2.get("overall") or [])},
    }
    (out_dir / "quang_cao_moi.json").write_text(json.dumps(qc_moi, ensure_ascii=False, indent=2), encoding="utf-8")

    ti_le = l3.get("aspect_ratio", "4:5 (dọc)")
    svg_txt = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="420" height="420" viewBox="0 0 420 420">'
        f'<rect width="420" height="420" fill="#f8fafc" stroke="#cbd5e1" stroke-width="2"/>'
        f'<rect x="28" y="24" width="364" height="58" rx="8" fill="#dbeafe" stroke="#2563eb"/>'
        f'<text x="210" y="58" font-size="12.5" font-weight="bold" text-anchor="middle" fill="#1e3a8a">{ti_le} · {l3.get("layout_type", "Sản phẩm ở trung tâm")}</text>'
        f'<rect x="52" y="102" width="316" height="216" rx="10" fill="#fef3c7" stroke="#d97706"/>'
        f'<text x="210" y="214" font-size="13" font-weight="bold" text-anchor="middle" fill="#92400e">TRỌNG TÂM 3×3: {pos3.get("product", "Giữa-Giữa")}</text>'
        f'<rect x="28" y="338" width="364" height="54" rx="8" fill="#dcfce7" stroke="#16a34a"/>'
        f'<text x="210" y="370" font-size="12.5" font-weight="bold" text-anchor="middle" fill="#166534">CTA: {new_cta or "Bài đăng ảnh thuần (không CTA)"}</text>'
        f'</svg>'
    )
    (out_dir / "khung_bo_cuc.svg").write_text(svg_txt, encoding="utf-8")
    (out_dir / "prompt_anh.txt").write_text(
        f"Ảnh quảng cáo Facebook mới hoàn toàn, tỷ lệ {ti_le}, chủ đề {topic}, cảm xúc {', '.join(sentiments_goc)}, "
        f"bố cục {l3.get('layout_type')}, trọng tâm tại {pos3.get('product')}, bảng màu {', '.join(palette[:3])}, "
        f"nội dung mới: {ten_sp} ({chi_tiet_moi}).",
        encoding="utf-8",
    )

    return f"[2/3] Đã dựng lại mẫu mới offline từ {qc_id} (giữ đúng khung {ti_le} & cấu trúc 4 lớp)."
