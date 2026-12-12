#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Bước 1: Mổ xẻ một mẫu quảng cáo Facebook bất kỳ thành cấu trúc 4 lớp
(Lớp 1: Nội dung & cảm xúc, Lớp 2: Chiến thuật thuyết phục,
 Lớp 3: Bố cục hình ảnh & vai trò ô chữ, Lớp 4: Cơ chế offer)
và trích xuất đầy đủ 5 ô chữ Facebook (primary_text, headline, description, cta, display_link) + text_in_image.
Hỗ trợ đồng bộ cả chế độ 'api' và 'rule', tương thích trực tiếp với demo_web.py, chay_tron_vong.py, dung_lai.py, kiem_thu.py.
"""

import argparse
import base64
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from PIL import Image

import cau_truc_du_lieu as M
import kiem_tra_du_lieu as kt

ROOT = Path(__file__).resolve().parent
GEMINI_DEFAULT_MODEL = "gemini-2.5-flash"
GEMINI_FALLBACK_MODELS = (
    "gemini-2.5-flash",
    "gemini-3.5-flash-lite",
    "gemini-2.5-flash-lite",
    "gemini-3.8-flash",
)

DEF_L2 = {
    "Guarantees": "Cam kết hoàn tiền, bảo hành, đổi trả hoặc đảm bảo chất lượng không rủi ro.",
    "Authority": "Dẫn chứng chuyên gia, tổ chức uy tín, chứng nhận, giải thưởng hoặc đối tác lớn.",
    "Trustworthiness": "Tạo niềm tin bằng thông tin minh bạch, thương hiệu lâu năm, chính hãng.",
    "Social Identity": "Nhấn vào bản sắc nhóm khách hàng mục tiêu (sinh viên, mẹ bỉm, dân văn phòng...).",
    "Social Proof": "Dẫn số lượng người dùng, đánh giá 5 sao, phản hồi khách hàng, lượt bán.",
    "Concreteness": "Đưa con số, ngày giờ, mức giảm, địa điểm hoặc chi tiết cụ thể, kiểm chứng được.",
    "Anchoring & Comparison": "Đặt giá gốc cạnh giá ưu đãi hoặc so sánh trước/sau để tạo neo giá trị.",
    "Social Impact": "Nhấn vào tác động tích cực tới cộng đồng, môi trường hoặc xã hội.",
    "Reciprocity": "Tặng quà, miễn phí dùng thử, mua 1 tặng 1 hoặc trao giá trị trước.",
    "Foot in the door": "Kêu gọi bước nhỏ dễ làm trước (bình luận, nhắn tin, đăng ký nhận tài liệu).",
    "Overcoming Resistance": "Giải đáp rào cản phổ biến (trả góp 0%, miễn phí ship, không cần điều kiện phức tạp).",
    "Scarcity": "Giới hạn số lượng suất, thời gian áp dụng hoặc cơ hội hiếm có.",
    "Anthropomorphism": "Nhân hóa sản phẩm/linh vật để tạo sự gần gũi, hài hước.",
    "Amazed": "Gây bất ngờ mạnh bằng con số, giải thưởng lớn hoặc hình ảnh ấn tượng.",
    "Fashionable": "Nhấn vào tính thời thượng, sang trọng, xu hướng mới.",
    "Active": "Gợi năng lượng vận động, năng động, bứt phá.",
    "Eager": "Khơi gợi sự háo hức, thèm muốn, mong đợi trải nghiệm sản phẩm.",
    "Feminine": "Tôn nét dịu dàng, tinh tế, chăm sóc bản thân.",
    "Creative": "Cách thể hiện độc đáo, mới lạ, phá cách về hình ảnh hoặc câu chữ.",
    "Cheerful": "Không khí vui tươi, rộn ràng, tích cực, lễ hội.",
    "Unclear": "Chưa xác định rõ chiến thuật thuyết phục.",
}


def lam_sach_api_key(raw_key: str) -> str:
    return str(raw_key or "").strip().strip('"').strip("'").strip("[]").strip()


def _chuan_hoa_ten_model_gemini(model: str | None) -> str:
    clean_model = str(model or GEMINI_DEFAULT_MODEL).strip().strip('"').strip("'").strip("[]").strip()
    if clean_model.startswith("models/"):
        clean_model = clean_model[len("models/"):]
    return clean_model or GEMINI_DEFAULT_MODEL


def _danh_sach_model_gemini(primary_model: str | None = None) -> list[str]:
    out = []
    for m in (
        primary_model,
        os.environ.get("MO_HINH"),
        os.environ.get("GEMINI_MODEL"),
        *GEMINI_FALLBACK_MODELS,
    ):
        if m:
            cm = _chuan_hoa_ten_model_gemini(m)
            if cm not in out:
                out.append(cm)
    return out


def tao_gemini_url(model: str, api_key: str) -> str:
    clean_model = _chuan_hoa_ten_model_gemini(model)
    clean_key = lam_sach_api_key(api_key)
    return urllib.parse.urlunsplit((
        "https",
        "generativelanguage.googleapis.com",
        f"/v1beta/models/{clean_model}:generateContent",
        urllib.parse.urlencode({"key": clean_key}),
        "",
    ))


def nap_env_neu_co(base_dir: Path = ROOT):
    for env_path in (base_dir / ".env", base_dir.parent / ".env"):
        if env_path.exists():
            try:
                for line in env_path.read_text(encoding="utf-8", errors="replace").splitlines():
                    ln = line.strip()
                    if not ln or ln.startswith("#") or "=" not in ln:
                        continue
                    k, v = ln.split("=", 1)
                    k = k.strip()
                    v = lam_sach_api_key(v)
                    if k and v and not os.environ.get(k):
                        os.environ[k] = v
            except Exception:
                pass
    for env_k in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY"):
        if os.environ.get(env_k):
            os.environ[env_k] = lam_sach_api_key(os.environ[env_k])


def nap_env(base_dir: Path = ROOT):
    nap_env_neu_co(base_dir)


def _chuan_hoa_chinh_ta_an_toan(text: str | None) -> str | None:
    if text is None:
        return None
    s = re.sub(r"\s+", " ", str(text)).strip()
    if not s:
        return None
    try:
        import doc_anh_rule
        if hasattr(doc_anh_rule, "chuan_hoa_chinh_ta_viet"):
            return doc_anh_rule.chuan_hoa_chinh_ta_viet(s)
    except Exception:
        pass
    return s


def _lam_sach_truong_rong(val, chuan_ta: bool = True):
    if val is None:
        return None
    if isinstance(val, str):
        s = val.strip()
        if not s or s.lower() in ("null", "none", "không có", "không thấy", "n/a"):
            return None
        return _chuan_hoa_chinh_ta_an_toan(s) if chuan_ta else s
    return val


def trich_json(text: str):
    """Trích đối tượng JSON từ phản hồi AI (hỗ trợ cả markdown ```json)."""
    s = (text or "").strip()
    m = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", s, flags=re.IGNORECASE)
    if m:
        s = m.group(1).strip()
    try:
        return json.loads(s)
    except Exception:
        pass
    start = s.find("{")
    end = s.rfind("}")
    if start != -1 and end > start:
        return json.loads(s[start : end + 1])
    start_l = s.find("[")
    end_l = s.rfind("]")
    if start_l != -1 and end_l > start_l:
        return json.loads(s[start_l : end_l + 1])
    raise ValueError("Không tìm thấy JSON hợp lệ trong phản hồi.")


def chon_nha_cung_cap(pref: str = "auto") -> str | None:
    nap_env_neu_co()
    if pref and pref != "auto":
        if pref == "gemini" and (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")):
            return "gemini"
        if pref == "anthropic" and os.environ.get("ANTHROPIC_API_KEY"):
            return "anthropic"
        if pref == "openai" and os.environ.get("OPENAI_API_KEY"):
            return "openai"
        return None
    if os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"):
        return "gemini"
    if os.environ.get("ANTHROPIC_API_KEY"):
        return "anthropic"
    if os.environ.get("OPENAI_API_KEY"):
        return "openai"
    return None


def model_mac_dinh(provider: str) -> str:
    if provider == "gemini":
        env_m = os.environ.get("MO_HINH") or os.environ.get("GEMINI_MODEL")
        return _chuan_hoa_ten_model_gemini(env_m)
    if provider == "anthropic":
        return "claude-3-5-sonnet-latest"
    return "gpt-4o-mini"


def _mime_tu_duong_dan(p: Path) -> str:
    ext = p.suffix.lower()
    if ext == ".png":
        return "image/png"
    if ext == ".webp":
        return "image/webp"
    return "image/jpeg"


def _post_gemini_voi_retry(payload: dict, api_key: str, primary_model: str | None = None) -> tuple[dict, str]:
    """Gọi Gemini API có tự động retry khi gặp 503/429 và xoay vòng sang model dự phòng."""
    models = _danh_sach_model_gemini(primary_model)
    last_err = "Không gọi được Gemini API."
    body_bytes = json.dumps(payload).encode("utf-8")

    for model in models:
        url = tao_gemini_url(model, api_key)
        for attempt in range(3):
            req = urllib.request.Request(
                url,
                data=body_bytes,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=60) as resp:
                    raw_res = json.loads(resp.read().decode("utf-8"))
                return raw_res, model
            except urllib.error.HTTPError as he:
                body_err = he.read().decode("utf-8", errors="replace")
                try:
                    err_msg = (json.loads(body_err).get("error") or {}).get("message") or body_err[:300]
                except Exception:
                    err_msg = body_err[:300]
                last_err = f"HTTP {he.code} ({model}): {err_msg}"
                if he.code in (400, 401, 403) and ("API key" in err_msg or "API_KEY" in err_msg):
                    raise RuntimeError(last_err)
                if he.code == 404:
                    break
                if he.code in (429, 500, 502, 503, 504):
                    if attempt < 2:
                        time.sleep(2.0 * (attempt + 1))
                        continue
                    break
                raise RuntimeError(last_err)
            except Exception as ex:
                last_err = f"Lỗi kết nối ({model}): {type(ex).__name__}: {ex}"
                if attempt < 1:
                    time.sleep(1.5)
                    continue
                break

    raise RuntimeError(last_err)


def goi_llm_da_phuong_thuc(
    provider: str,
    model: str,
    prompt: str,
    image_path: str | Path | None = None,
    history: list[dict] | None = None,
    max_tokens: int = 2500,
    system: str | None = None,
) -> str:
    nap_env_neu_co()
    if provider == "gemini":
        api_key = lam_sach_api_key(os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "")
        if not api_key:
            raise RuntimeError("Thiếu GEMINI_API_KEY.")
        contents = []
        for h in history or []:
            role = "model" if h.get("role") == "assistant" else "user"
            contents.append({"role": role, "parts": [{"text": str(h.get("content", ""))}]})
        cur_parts = [{"text": prompt}]
        if image_path and Path(image_path).exists():
            p = Path(image_path)
            cur_parts.append({
                "inlineData": {
                    "mimeType": _mime_tu_duong_dan(p),
                    "data": base64.b64encode(p.read_bytes()).decode("ascii"),
                }
            })
        contents.append({"role": "user", "parts": cur_parts})
        payload = {
            "contents": contents,
            "generationConfig": {"temperature": 0.15, "maxOutputTokens": max_tokens},
        }
        if system:
            payload["systemInstruction"] = {"parts": [{"text": system}]}

        raw, _ = _post_gemini_voi_retry(payload, api_key, primary_model=model)
        parts = ((raw.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
        return "".join(p.get("text", "") for p in parts).strip()

    if provider == "openai":
        api_key = lam_sach_api_key(os.environ.get("OPENAI_API_KEY") or "")
        msgs = []
        if system:
            msgs.append({"role": "system", "content": system})
        for h in history or []:
            msgs.append({"role": h.get("role", "user"), "content": str(h.get("content", ""))})
        msgs.append({"role": "user", "content": prompt})
        req = urllib.request.Request(
            "[https://api.openai.com/v1/chat/completions](https://api.openai.com/v1/chat/completions)",
            data=json.dumps({"model": model or "gpt-4o-mini", "messages": msgs, "max_tokens": max_tokens}).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        return raw["choices"][0]["message"]["content"].strip()

    if provider == "anthropic":
        api_key = lam_sach_api_key(os.environ.get("ANTHROPIC_API_KEY") or "")
        msgs = [{"role": h.get("role", "user"), "content": str(h.get("content", ""))} for h in (history or [])]
        msgs.append({"role": "user", "content": prompt})
        payload = {"model": model or "claude-3-5-sonnet-latest", "max_tokens": max_tokens, "messages": msgs}
        if system:
            payload["system"] = system
        req = urllib.request.Request(
            "[https://api.anthropic.com/v1/messages](https://api.anthropic.com/v1/messages)",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        return "".join(b.get("text", "") for b in raw.get("content", [])).strip()

    raise RuntimeError(f"Nhà cung cấp không được hỗ trợ: {provider}")


def _chuan_hoa_enum(val, allowed: list[str], fallback: str, mapping: dict[str, str] | None = None) -> str:
    if isinstance(val, str):
        s = val.strip()
        if s in allowed:
            return s
        low = s.lower()
        for a in allowed:
            if a.lower() == low:
                return a
        if mapping:
            for k, v in mapping.items():
                if k in low and v in allowed:
                    return v
    return fallback


def _chuan_hoa_list_enum(
    vals, allowed: list[str], lo: int, hi: int, fallback: list[str], mapping: dict[str, str] | None = None
) -> list[str]:
    if isinstance(vals, str):
        vals = [x.strip() for x in re.split(r"[,;|]+", vals) if x.strip()]
    out = []
    if isinstance(vals, list):
        for v in vals:
            s = str(v or "").strip()
            if not s:
                continue
            matched = None
            for a in allowed:
                if a.lower() == s.lower():
                    matched = a
                    break
            if not matched and mapping:
                sl = s.lower()
                for k, target in mapping.items():
                    if k in sl and target in allowed:
                        matched = target
                        break
            if matched and matched not in out:
                out.append(matched)
    if not out:
        out = list(fallback)
    return out[:hi] if len(out) >= lo else (out + [x for x in fallback if x not in out])[:hi]

_ASPECT_MAP = {
    "16:9": "1.91:1 (ngang)",
    "1.91:1": "1.91:1 (ngang)",
    "ngang": "1.91:1 (ngang)",
    "landscape": "1.91:1 (ngang)",
    "wide": "1.91:1 (ngang)",
    "1:1": "1:1 (vuông)",
    "vuông": "1:1 (vuông)",
    "square": "1:1 (vuông)",
    "9:16": "9:16 (dọc đứng)",
    "story": "9:16 (dọc đứng)",
    "4:5": "4:5 (dọc)",
    "dọc": "4:5 (dọc)",
}
_TOPIC_MAP = {
    "food": "restaurant", "pizza": "restaurant", "beverage": "coffee", "tea": "coffee",
    "drink": "soda", "jewelry": "shopping", "fashion": "clothing", "tech": "electronics",
    "ai": "software", "app": "software", "finance": "financial", "real_estate": "home_improvement",
    "health": "healthcare", "dental": "healthcare", "cosmetic": "beauty", "event": "media",
    "concert": "media", "music": "media", "sausage": "seasoning", "meat": "seasoning",
    "dairy": "seasoning", "milk": "seasoning", "butter": "seasoning",
}
_SENT_MAP = {
    "excited": "eager", "happy": "cheerful", "joyful": "cheerful", "urgent": "alert",
    "romantic": "loving", "luxury": "fashionable", "warm": "loving", "fun": "amused",
    "curious": "amazed", "trust": "confident", "professional": "confident",
}
_L1_STRAT_MAP = {
    "metaphor": "Symbol", "storytelling": "Human", "humor": "Surprise",
    "minimalist": "Literal", "social": "Human",
}
_L2_STRAT_MAP = {
    "urgency": "Scarcity", "emotional": "Cheerful", "problem-solution": "Overcoming Resistance",
    "discount": "Reciprocity", "free": "Reciprocity", "gift": "Reciprocity", "coupon": "Reciprocity",
    "number": "Concreteness", "price": "Concreteness", "guarantee": "Guarantees",
    "proof": "Social Proof", "expert": "Authority", "trust": "Trustworthiness",
    "comparison": "Anchoring & Comparison", "cta": "Foot in the door",
}
_PROMISE_MAP = {
    "trúng": "Mua 1 tặng 1 / tặng kèm", "quà": "Mua 1 tặng 1 / tặng kèm", "tặng": "Mua 1 tặng 1 / tặng kèm",
    "giải thưởng": "Mua 1 tặng 1 / tặng kèm", "lucky draw": "Mua 1 tặng 1 / tặng kèm",
    "coupon": "Mua 1 tặng 1 / tặng kèm", "e-coupon": "Mua 1 tặng 1 / tặng kèm",
    "%": "Giảm giá theo %", "chiết khấu": "Giảm giá theo %",
    "cố định": "Giảm giá số tiền cố định", "tiền": "Giảm giá số tiền cố định",
    "giá": "Giá đặc biệt / bảng giá", "ship": "Miễn phí vận chuyển", "vận chuyển": "Miễn phí vận chuyển",
    "miễn phí": "Dùng thử / miễn phí", "dùng thử": "Dùng thử / miễn phí",
    "trả góp": "Trả góp / trả sau", "bảo hành": "Bảo hành / hoàn trả", "hoàn": "Bảo hành / hoàn trả",
    "học bổng": "Học bổng / ưu đãi tổ chức", "voucher": "Giá đặc biệt / bảng giá",
}
_COND_MAP = {
    "thời gian": "Thời gian", "ngày": "Thời gian", "hạn": "Thời gian",
    "số lượng": "Số lượng", "suất": "Số lượng", "giới hạn": "Số lượng",
    "tối thiểu": "Mức tối thiểu mua", "đơn từ": "Mức tối thiểu mua", "hóa đơn": "Mức tối thiểu mua",
    "kênh": "Kênh đặt hàng bắt buộc", "loại trừ": "Loại trừ khuyến mãi khác",
    "đối tượng": "Đối tượng / điều kiện tham gia", "tham gia": "Đối tượng / điều kiện tham gia",
    "không thấy": "Không thấy điều kiện", "không có": "Không thấy điều kiện",
}
_CHAN_MAP = {
    "cta": "Nút CTA", "nút": "Nút CTA", "hotline": "Hotline", "điện thoại": "Hotline",
    "web": "Website", "link": "Website", "app": "Ứng dụng", "ứng dụng": "Ứng dụng",
    "nhắn": "Nhắn tin", "inbox": "Nhắn tin", "messenger": "Nhắn tin", "cửa hàng": "Cửa hàng", "mã": "Mã giảm giá",
}


def _goi_gemini_multimodal(prompt: str, img_path: Path, api_key: str) -> dict:
    mime = _mime_tu_duong_dan(img_path)
    b64_data = base64.b64encode(img_path.read_bytes()).decode("ascii")

    payload = {
        "contents": [
            {
                "parts": [
                    {"text": prompt},
                    {"inlineData": {"mimeType": mime, "data": b64_data}},
                ]
            }
        ],
        "generationConfig": {
            "temperature": 0.05,
            "responseMimeType": "application/json",
        },
    }

    raw_res, model_used = _post_gemini_voi_retry(payload, api_key)
    parts = ((raw_res.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
    txt = "".join(p.get("text", "") for p in parts).strip()
    if not txt:
        raise RuntimeError(f"Model {model_used} trả về phản hồi rỗng.")
    parsed = trich_json(txt)
    if isinstance(parsed, list) and parsed:
        parsed = parsed[0]
    if not isinstance(parsed, dict):
        raise RuntimeError(f"Model {model_used} trả về dữ liệu không đúng định dạng JSON đối tượng.")
    parsed["_model_used"] = model_used
    return parsed


def phan_tich_anh_api(img_path: Path, qc_id: str, out_json: Path) -> tuple[dict, str]:
    nap_env_neu_co()
    if not img_path.exists():
        raise FileNotFoundError(f"Không tìm thấy tệp ảnh gốc: {img_path}")

    api_key = lam_sach_api_key(os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "")
    if not api_key:
        raise RuntimeError(
            "Chưa thiết lập GEMINI_API_KEY. Hãy chạy lệnh trong PowerShell:\n"
            '$env:GEMINI_API_KEY="YOUR_API_KEY"'
        )

    with Image.open(img_path) as im:
        w, h = im.size

    try:
        import doc_anh_rule
        media_geo = doc_anh_rule.do_khung_media_chinh_xac(img_path)
    except Exception:
        media_geo = {
            "bbox": [0, 0, w, h],
            "width": w,
            "height": h,
            "exact_ratio": round(w / max(h, 1), 4),
            "aspect_enum": "1.91:1 (ngang)" if w > h * 1.25 else ("1:1 (vuông)" if abs(w - h) <= w * 0.15 else "4:5 (dọc)"),
            "is_grid_collage": False,
            "grid_layout": "1_khung",
            "so_anh_con": 1,
        }

    prompt = f"""Bạn là chuyên gia phân tích cấu trúc quảng cáo Facebook (chuẩn lược đồ 4 lớp v1.0).
Hãy quan sát thật kỹ ảnh quảng cáo đính kèm (mã: {qc_id}) và thực hiện 2 nhiệm vụ với độ chính xác tuyệt đối từng từ, từng dấu thanh tiếng Việt và chính tả:

NHIỆM VỤ 1: ĐỌC CHÍNH XÁC TỪNG CHỮ (NGUYÊN VĂN, ĐỦ DẤU TIẾNG VIỆT, ĐÚNG CHÍNH TẢ) CỦA 5 Ô CHỮ FACEBOOK & CHỮ TRÊN ẢNH:
- advertiser: Tên Fanpage đăng bài ở góc trên bên trái (bỏ dấu tích xanh, bỏ nhãn "Được tài trợ" / "Sponsored"). Nếu đây là ảnh poster rời không có khung Facebook thì suy ra tên thương hiệu/logo trên ảnh (hoặc "Trang quảng cáo").
- primary_text: Toàn bộ nội dung bài viết nằm phía trên hình ảnh (bỏ nhãn "Được tài trợ"/"Sponsored" và bỏ nút giao diện "Xem thêm"/"Ẩn bớt"). Nếu không có bài viết phía trên ảnh thì để null.
- display_link: Tên miền/link hoặc nhãn nền tảng chữ in hoa nhỏ (như MESSENGER, WHATSAPP, INSTAGRAM...) nằm ở thanh chân trang bên dưới ảnh (CHỈ điền nếu thực sự có ở thanh chân trang; nếu không có để null).
- headline: Dòng tiêu đề in đậm nằm ở thanh chân trang bên dưới ảnh (CHỈ điền nếu có thanh chân trang bên dưới ảnh; nếu không có để null).
- description: Dòng mô tả phụ nằm dưới headline ở thanh chân trang (nếu không có để null).
- cta: Chữ trên nút kêu gọi hành động ở góc phải thanh chân trang như "Tìm hiểu thêm", "Mua ngay", "Đăng ký", "Đăng ký ngay", "Gửi tin nhắn", "Đặt ngay"... (nếu không có nút CTA ở thanh chân trang thì để null).
- text_in_image: Toàn bộ chữ hiển thị BÊN TRONG khung hình ảnh quảng cáo, **SẮP XẾP THEO CỠ CHỮ TỪ LỚN NHẤT ĐẾN NHỎ NHẤT** (tiêu đề chính lớn nhất đặt đầu tiên, tiếp đến phụ đề/thông số/nút bấm trong ảnh, cuối cùng mới đến tên thương hiệu/logo nhỏ), ngăn cách bằng " | ". Đọc chính xác từng con số, đơn vị, ký hiệu và dấu tiếng Việt. Nếu ảnh hoàn toàn không có chữ thì để null.

NHIỆM VỤ 2: MỔ XẺ CẤU TRÚC THÀNH 4 LỚP CHUẨN XÁC:
- Lớp 1 (layer1 - Nội dung & Cảm xúc):
  + topic: Chọn 1 trong {M.L1_TOPIC}.
  + sentiments: Chọn 1-3 cảm xúc trong {M.L1_SENTIMENT}.
  + strategies: Chọn 1-2 thủ pháp hình ảnh trong {M.L1_STRATEGY}.
  + symbolism: Danh sách biểu tượng/hình ảnh ẩn dụ nếu có (mảng rỗng nếu không).
  + action_reason: {{"action": "Hành động mong muốn của khách hàng", "reason": "Lý do thuyết phục chính"}}.
- Lớp 2 (layer2 - Chiến thuật thuyết phục):
  + overall: Chọn 1-3 chiến thuật chủ đạo trong {M.L2_STRATEGY}.
  + by_field: Phân tích cho đủ 4 ô: primary_text, headline, description, image. Với mỗi ô ghi "status" ("labeled" nếu ô đó hiển thị và mang chiến thuật, "duplicate" nếu lặp lại ô khác, "not_visible" nếu ô đó không có trên bài) và "strategies" (mảng từ {M.L2_STRATEGY}, rỗng [] nếu status != "labeled").
  + evidence: Trích dẫn bằng chứng câu chữ/chi tiết hình ảnh chứng minh chiến thuật.
- Lớp 3 (layer3 - Bố cục hình ảnh, Phong cách đồ họa & Vai trò ô chữ):
  + format: Chọn 1 trong {M.ENUMS["format"]}. Nếu vùng media có nhãn "TRỰC TIẾP"/"LIVE", nút phát video hoặc thanh thời lượng ở đáy khung, BẮT BUỘC chọn "Video". Nếu ghép nhiều ảnh con tách biệt bởi rãnh trắng/đen thành lưới album (2 trên + 3 dưới, 2x2, 1 trên + 2 dưới...), BẮT BUỘC chọn "Nhiều ảnh (Album)".
  + grid_layout: Kiểu chia lưới ảnh con ("1_khung" nếu là Ảnh đơn/Video; hoặc "2_tren_3_duoi", "2x2", "1_tren_2_duoi", "1_trai_2_phai", "1_hang_2_cot" nếu là Nhiều ảnh (Album)).
  + so_anh_con: Số nguyên đếm số ô ảnh con hiển thị trong lưới (ví dụ 5 với bố cục 2 trên + 3 dưới, 1 nếu là Ảnh đơn/Video).
  + aspect_ratio: Tỷ lệ khung RIÊNG CỦA VÙNG ẢNH MEDIA (không tính phần chữ Facebook bên trên/dưới), chọn đúng 1 trong {M.ENUMS["aspect"]}.
  + layout_type: Chọn đúng 1 trong {M.ENUMS["layout"]}.
  + visual_style: Mô tả ngắn gọn phong cách đồ họa & chất liệu hình ảnh của vùng ảnh media (ví dụ: "Poster đồ họa vector 2D/3D tươi sáng, nền vàng kem ấm, vật phẩm trung tâm nổi bật" hoặc "Ảnh chụp studio thực tế ánh sáng tự nhiên").
  + color_palette: Mảng 3 mã màu Hex chủ đạo nhất của vùng ảnh media (ví dụ: ["#FDE68A", "#DC2626", "#FFFFFF"]).
  + components: {{"logo": true/false, "product": true/false, "human": true/false, "overlay_text": true/false}}.
  + positions: Vị trí theo lưới 3x3 trong {M.ENUMS["position"]} cho 3 thành phần: "logo", "product", "text_block" (nếu component=false thì BẮT BUỘC ghi "Không có").
  + focal_element: Điểm nhấn thị giác chính của bức ảnh.
  + text_ratio: Chọn 1 trong {M.ENUMS["text_ratio"]} (nếu overlay_text=false thì BẮT BUỘC ghi "Không có chữ").
  + text_fields:
    "primary": {{"role": chọn 1 trong {M.ENUMS["role"]}, "length": chọn 1 trong {M.ENUMS["pt_length"]}, "truncated": chọn 1 trong {M.ENUMS["truncated"]}}},
    "headline": {{"role": chọn 1 trong {M.ENUMS["role"]} ("Không thấy" nếu headline=null)}},
    "description": {{"role": chọn 1 trong {M.ENUMS["role"]} ("Không thấy" nếu description=null)}}.
- Lớp 4 (layer4 - Cơ chế Offer: Hứa gì · Điều kiện gì · Nhận bằng cách nào):
  + has_offer: true nếu có ưu đãi/giảm giá/tặng quà/trúng thưởng/dùng thử/học bổng/voucher/miễn phí; false nếu chỉ giới thiệu sản phẩm/thương hiệu.
  + promise_types: Chọn 1-3 trong {M.ENUMS["promise"]} (nếu has_offer=false thì BẮT BUỘC ["Không có offer"]).
  + promise_text: Nội dung lời hứa/ưu đãi cụ thể (null nếu has_offer=false).
  + price: Mức giá hoặc giải thưởng/mức giảm cụ thể (null nếu không có).
  + conditions: Chọn 1-2 trong {M.ENUMS["condition"]} (nếu has_offer=false thì BẮT BUỘC ["Không áp dụng (không có offer)"]).
  + conditions_text: Mô tả điều kiện chi tiết (null nếu không có).
  + how_to_get: {{"channels": chọn 1-2 trong {M.ENUMS["channel"]}, "cta_text": null hoặc chuỗi, "link": null hoặc chuỗi}}.
  + completeness: Chọn 1 trong {M.ENUMS["completeness"]}.
  + evidence: Bằng chứng về offer/kênh hành động trên bài quảng cáo.

Trả về DUY NHẤT một đối tượng JSON hợp lệ (không bọc markdown ```json) theo đúng cấu trúc:
{{
  "schema_version": "1.0",
  "id": "{qc_id}",
  "status": "draft",
  "split": "test",
  "meta": {{"advertiser": "...", "language": "vi", "library_id": null, "start_date": null}},
  "creative": {{
    "image_file": "{img_path.name}",
    "primary_text": "...",
    "headline": null,
    "description": null,
    "cta": null,
    "display_link": null,
    "text_in_image": null,
    "notes": ""
  }},
  "layer1": {{...}},
  "layer2": {{...}},
  "layer3": {{...}},
  "layer4": {{...}}
}}"""

    raw = _goi_gemini_multimodal(prompt, img_path, api_key)
    model_used = raw.pop("_model_used", GEMINI_DEFAULT_MODEL)

    meta = raw.get("meta") if isinstance(raw.get("meta"), dict) else {}
    cr = raw.get("creative") if isinstance(raw.get("creative"), dict) else {}
    l1 = raw.get("layer1") if isinstance(raw.get("layer1"), dict) else {}
    l2 = raw.get("layer2") if isinstance(raw.get("layer2"), dict) else {}
    l3 = raw.get("layer3") if isinstance(raw.get("layer3"), dict) else {}
    l4 = raw.get("layer4") if isinstance(raw.get("layer4"), dict) else {}

    advertiser = _lam_sach_truong_rong(meta.get("advertiser")) or "Trang quảng cáo"
    primary_text = _lam_sach_truong_rong(cr.get("primary_text"))
    headline = _lam_sach_truong_rong(cr.get("headline"))
    description = _lam_sach_truong_rong(cr.get("description"))
    cta = _lam_sach_truong_rong(cr.get("cta"))
    display_link = _lam_sach_truong_rong(cr.get("display_link"), chuan_ta=False)
    if display_link:
        display_link = display_link.upper()

    text_in_image = cr.get("text_in_image")
    if isinstance(text_in_image, list):
        segs = [_lam_sach_truong_rong(str(x)) for x in text_in_image]
        text_in_image = " | ".join(x for x in segs if x) or None
    else:
        text_in_image = _lam_sach_truong_rong(text_in_image)
        if text_in_image:
            segs = [_chuan_hoa_chinh_ta_an_toan(seg) for seg in re.split(r"\s*\|\s*", text_in_image) if seg.strip()]
            text_in_image = " | ".join(x for x in segs if x) or None

    overall_l2 = _chuan_hoa_list_enum(
        l2.get("overall"), M.L2_STRATEGY, 1, 3, ["Trustworthiness", "Concreteness"], _L2_STRAT_MAP
    )
    by_f_raw = l2.get("by_field") if isinstance(l2.get("by_field"), dict) else {}
    by_f = {}
    for fn, val in [
        ("primary_text", primary_text),
        ("headline", headline),
        ("description", description),
        ("image", text_in_image or l1.get("topic") or True),
    ]:
        cur = by_f_raw.get(fn) if isinstance(by_f_raw.get(fn), dict) else {}
        st = cur.get("status")
        if not val:
            by_f[fn] = {"status": "not_visible", "strategies": []}
        elif st == "duplicate":
            by_f[fn] = {"status": "duplicate", "strategies": []}
        elif st == "none":
            by_f[fn] = {"status": "none", "strategies": []}
        else:
            sts = _chuan_hoa_list_enum(cur.get("strategies"), M.L2_STRATEGY, 1, 3, overall_l2[:2], _L2_STRAT_MAP)
            by_f[fn] = {"status": "labeled", "strategies": sts}

    comp_raw = l3.get("components") if isinstance(l3.get("components"), dict) else {}
    comp = {
        "logo": bool(comp_raw.get("logo", True)),
        "product": bool(comp_raw.get("product", True)),
        "human": bool(comp_raw.get("human", False)),
        "overlay_text": bool(comp_raw.get("overlay_text", bool(text_in_image))),
    }
    pos_raw = l3.get("positions") if isinstance(l3.get("positions"), dict) else {}
    pos = {
        "logo": _chuan_hoa_enum(pos_raw.get("logo"), M.ENUMS["position"], "Trên-Trái") if comp["logo"] else "Không có",
        "product": _chuan_hoa_enum(pos_raw.get("product"), M.ENUMS["position"], "Giữa-Giữa") if comp["product"] else "Không có",
        "text_block": _chuan_hoa_enum(pos_raw.get("text_block"), M.ENUMS["position"], "Trên-Giữa") if comp["overlay_text"] else "Không có",
    }

    text_ratio = (
        _chuan_hoa_enum(l3.get("text_ratio"), M.ENUMS["text_ratio"], "20-50%" if text_in_image else "<20%")
        if comp["overlay_text"]
        else "Không có chữ"
    )

    has_offer = bool(l4.get("has_offer", False))
    tf_raw = l3.get("text_fields") if isinstance(l3.get("text_fields"), dict) else {}
    pt_tf = tf_raw.get("primary") if isinstance(tf_raw.get("primary"), dict) else {}
    hl_tf = tf_raw.get("headline") if isinstance(tf_raw.get("headline"), dict) else {}
    ds_tf = tf_raw.get("description") if isinstance(tf_raw.get("description"), dict) else {}

    p_role = _chuan_hoa_enum(
        pt_tf.get("role"),
        M.ENUMS["role"],
        ("Không thấy" if not primary_text else ("Nêu offer" if has_offer else "Kể chuyện / giới thiệu")),
    )
    h_role = "Không thấy" if not headline else _chuan_hoa_enum(hl_tf.get("role"), M.ENUMS["role"], "Nêu offer")
    d_role = "Không thấy" if not description else _chuan_hoa_enum(ds_tf.get("role"), M.ENUMS["role"], "Mô tả tính năng")

    if not has_offer:
        promise_types = [M.NO_OFFER]
        conditions = [M.NA_COND]
        completeness = M.NA_COND
        promise_text = None
        price_val = None
        cond_text = None
    else:
        promise_types = _chuan_hoa_list_enum(
            l4.get("promise_types"), M.ENUMS["promise"], 1, 3, ["Khác"], _PROMISE_MAP
        )
        if M.NO_OFFER in promise_types and len(promise_types) > 1:
            promise_types = [x for x in promise_types if x != M.NO_OFFER]
        if promise_types == [M.NO_OFFER]:
            promise_types = ["Khác"]
        conditions = _chuan_hoa_list_enum(
            l4.get("conditions"), M.ENUMS["condition"], 1, 2, ["Không thấy điều kiện"], _COND_MAP
        )
        if M.NA_COND in conditions:
            conditions = [x for x in conditions if x != M.NA_COND] or ["Không thấy điều kiện"]
        promise_text = _lam_sach_truong_rong(l4.get("promise_text"))
        price_val = _lam_sach_truong_rong(l4.get("price"), chuan_ta=False)
        cond_text = _lam_sach_truong_rong(l4.get("conditions_text"))
        completeness = _chuan_hoa_enum(l4.get("completeness"), M.ENUMS["completeness"], "Thiếu 1 phần")
        if completeness == M.NA_COND:
            completeness = "Thiếu 1 phần"

    htg_raw = l4.get("how_to_get") if isinstance(l4.get("how_to_get"), dict) else {}
    channels = _chuan_hoa_list_enum(
        htg_raw.get("channels"),
        M.ENUMS["channel"],
        1,
        2,
        (["Nút CTA"] if cta else (["Website"] if display_link else ["Không thấy"])),
        _CHAN_MAP,
    )

    color_palette = l3.get("color_palette") if isinstance(l3.get("color_palette"), list) else ["#FDE68A", "#DC2626", "#1E293B"]
    color_palette = [str(c).strip() for c in color_palette if str(c).strip()][:3] or ["#FDE68A", "#DC2626", "#1E293B"]
    topic = _chuan_hoa_enum(l1.get("topic"), M.L1_TOPIC, "other_service", _TOPIC_MAP)
    sentiments = _chuan_hoa_list_enum(l1.get("sentiments"), M.L1_SENTIMENT, 1, 3, ["confident"], _SENT_MAP)
    l1_strats = _chuan_hoa_list_enum(l1.get("strategies"), M.L1_STRATEGY, 1, 2, ["Literal"], _L1_STRAT_MAP)

    data = {
        "schema_version": M.SCHEMA_VERSION,
        "id": qc_id,
        "status": "draft",
        "split": "test",
        "meta": {
            "advertiser": advertiser,
            "language": _chuan_hoa_enum(meta.get("language"), M.ENUMS["language"], "vi"),
            "library_id": _lam_sach_truong_rong(meta.get("library_id"), chuan_ta=False),
            "start_date": _lam_sach_truong_rong(meta.get("start_date"), chuan_ta=False),
            "che_do": "api_gemini",
            "cong_cu_doc": f"Gemini Multimodal ({model_used})",
            "kich_thuoc_anh": f"{w}x{h}",
        },
        "creative": {
            "image_file": img_path.name,
            "primary_text": primary_text,
            "headline": headline,
            "description": description,
            "cta": cta,
            "display_link": display_link,
            "text_in_image": text_in_image,
            "notes": f"Trích xuất bằng {model_used}",
        },
        "layer1": {
            "topic": topic,
            "sentiments": sentiments,
            "strategies": l1_strats,
            "symbolism": [str(x) for x in (l1.get("symbolism") or []) if str(x).strip()],
            "action_reason": l1.get("action_reason") if isinstance(l1.get("action_reason"), dict) else {
                "action": f"Tìm hiểu sản phẩm / dịch vụ từ {advertiser}",
                "reason": "Thông điệp trực quan, đánh trúng nhu cầu khách hàng",
            },
        },
        "layer2": {
            "overall": overall_l2,
            "by_field": by_f,
            "hard_pairs": None,
            "missing_label": False,
            "wanted_label": None,
            "evidence": _lam_sach_truong_rong(l2.get("evidence")) or (text_in_image or primary_text or "")[:160] or None,
            "notes": f"Phân tích AI ({model_used})",
        },
        "layer3": {
            "format": _chuan_hoa_enum(
                l3.get("format"),
                M.ENUMS["format"],
                "Nhiều ảnh (Album)" if max(int(l3.get("so_anh_con") or 1), media_geo["so_anh_con"]) > 1 else "Ảnh đơn",
            ),
            "grid_layout": _lam_sach_truong_rong(l3.get("grid_layout"), chuan_ta=False) or media_geo["grid_layout"],
            "so_anh_con": max(1, int(l3.get("so_anh_con") or media_geo["so_anh_con"] or 1)),
            "aspect_ratio": _chuan_hoa_enum(l3.get("aspect_ratio"), M.ENUMS["aspect"], media_geo["aspect_enum"], _ASPECT_MAP),
            "kich_thuoc_media": {
                "bbox": media_geo["bbox"],
                "width": media_geo["width"],
                "height": media_geo["height"],
                "exact_ratio": media_geo["exact_ratio"],
            },
            "layout_type": _chuan_hoa_enum(l3.get("layout_type"), M.ENUMS["layout"], "Sản phẩm ở trung tâm"),
            "visual_style": _lam_sach_truong_rong(l3.get("visual_style")) or "Poster quảng cáo đồ họa thương mại hiện đại",
            "color_palette": color_palette,
            "components": comp,
            "positions": pos,
            "focal_element": _lam_sach_truong_rong(l3.get("focal_element")) or "Sản phẩm & thông điệp chính",
            "text_ratio": text_ratio,
            "text_fields": {
                "primary": {
                    "role": p_role,
                    "length": _chuan_hoa_enum(pt_tf.get("length"), M.ENUMS["pt_length"], "Trung bình (3-5 dòng)"),
                    "truncated": _chuan_hoa_enum(pt_tf.get("truncated"), M.ENUMS["truncated"], "Không"),
                },
                "headline": {"role": h_role},
                "description": {"role": d_role},
            },
            "notes": l3.get("notes") or "",
        },
        "layer4": {
            "has_offer": has_offer,
            "promise_types": promise_types,
            "promise_text": promise_text,
            "price": price_val,
            "conditions": conditions,
            "conditions_text": cond_text,
            "how_to_get": {
                "channels": channels,
                "cta_text": _lam_sach_truong_rong(htg_raw.get("cta_text")) or cta,
                "link": _lam_sach_truong_rong(htg_raw.get("link"), chuan_ta=False) or display_link,
            },
            "completeness": completeness,
            "evidence": _lam_sach_truong_rong(l4.get("evidence")) or (headline or primary_text or "")[:140] or None,
            "notes": l4.get("notes") or "",
        },
    }

    data = M.dam_bao_nhat_quan_4_lop(data)

    schema_p = ROOT / "schema_quang_cao_v1.json"
    if schema_p.exists():
        schema_obj = json.loads(schema_p.read_text(encoding="utf-8"))
        errs = []
        kt.validate(data, schema_obj, data["id"], errs)
        r_err, _ = kt.check_rules(data)
        if errs or r_err:
            data["creative"]["notes"] = (data["creative"]["notes"] or "") + f" | Cảnh báo kiểm tra: {len(errs + r_err)}"

    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    msg = (
        f"[1/3] Đã mổ xẻ ảnh bằng {model_used}: Trang='{advertiser}' | "
        f"Chủ đề={data['layer1']['topic']} | Khung={data['layer3']['aspect_ratio']}."
    )
    return data, msg


# ------------------------------------------------------------------ Tương thích CLI/Thư viện (dung_lai.py, kiem_thu.py)
def _bo_dau(s: str) -> str:
    s = (s or "").replace("đ", "d").replace("Đ", "D")
    s = unicodedata.normalize("NFD", s)
    return "".join(c for c in s if unicodedata.category(c) != "Mn").lower()


def lay_dau_vao(ad: dict) -> dict:
    cr = ad.get("creative") or {}
    mt = ad.get("meta") or {}
    return {
        "id": ad.get("id", "QC"),
        "split": ad.get("split", "unassigned"),
        "advertiser": mt.get("advertiser"),
        "language": mt.get("language", "vi"),
        "image_file": cr.get("image_file"),
        "primary_text": cr.get("primary_text"),
        "headline": cr.get("headline"),
        "description": cr.get("description"),
        "cta": cr.get("cta"),
        "display_link": cr.get("display_link"),
        "text_in_image": cr.get("text_in_image"),
    }


def du_doan_rule(inp: dict) -> dict:
    """Suy luận cấu trúc 4 lớp theo luật (offline) chuẩn schema v1.0."""
    pt = (_chuan_hoa_chinh_ta_an_toan(inp.get("primary_text")) or "").strip()
    hl = (_chuan_hoa_chinh_ta_an_toan(inp.get("headline")) or "").strip()
    ds = (_chuan_hoa_chinh_ta_an_toan(inp.get("description")) or "").strip()
    cta = (_chuan_hoa_chinh_ta_an_toan(inp.get("cta")) or "").strip()
    dl = (inp.get("display_link") or "").strip()
    ti = (_chuan_hoa_chinh_ta_an_toan(inp.get("text_in_image")) or "").strip()
    full = _bo_dau(" ".join([inp.get("advertiser") or "", pt, hl, ds, cta, dl, ti]))

    topic = "other_service"
    for kws, tp in [
        (("pizza", "nha hang", "ga ran", "burger", "buffet"), "restaurant"),
        (("tra sua", "ca phe", "coffee", "tra "), "coffee"),
        (("hoc bong", "ielts", "khoa hoc", "tieng anh", "tuyen sinh"), "education"),
        (("nha khoa", "rang", "kham", "y te", "suc khoe"), "healthcare"),
        (("xuc xich", "ponnie", "nuoc mam", "hat nem", "gia vi", "phomat", "mozzarella", "sua tuoi", "th true", "bo lat", "yogurt", "sua chua"), "seasoning"),
        (("my pham", "serum", "son", "kem duong", "spa"), "beauty"),
        (("ao ", "vay", "giay", "thoi trang"), "clothing"),
        (("dien thoai", "iphone", "laptop", "tai nghe"), "electronics"),
        (("game", "dau truong", "lien minh"), "game"),
    ]:
        if any(k in full for k in kws):
            topic = tp
            break

    l2 = []
    if any(k in full for k in ("%", "giam", "000", "200k", "100", "ngay", "gio", "tuan")):
        l2.append("Concreteness")
    if any(k in full for k in ("tang", "mien phi", "freeship", "mua 1", "qua", "voucher", "e-coupon", "coupon")):
        l2.append("Reciprocity")
    if any(k in full for k in ("duy nhat", "gioi han", "suat", "het ", "cuoi tuan", "hom nay", "co han")):
        l2.append("Scarcity")
    if any(k in full for k in ("bao hanh", "hoan tien", "cam ket")):
        l2.append("Guarantees")
    if any(k in full for k in ("chinh hang", "uy tin", "quoc te", "chuan")):
        l2.append("Trustworthiness")
    if not l2:
        l2 = ["Concreteness", "Trustworthiness"]
    l2 = l2[:3]

    sentiments = ["eager", "cheerful"] if any(k in full for k in ("giam", "tang", "uu dai", "ngon")) else ["confident", "educated"]

    by_field = {}
    for k, val in [("primary_text", pt), ("headline", hl), ("description", ds), ("image", ti or inp.get("image_file"))]:
        if val:
            by_field[k] = {"status": "labeled", "strategies": l2[:2]}
        else:
            by_field[k] = {"status": "not_visible", "strategies": []}

    has_m1t1 = any(k in full for k in ("mua 1 tang 1", "tang kem", "tang ngay", "qua tang", "e-coupon", "coupon"))
    has_pct = "%" in full and ("giam" in full or "ho tro" in full or "chiet khau" in full)
    has_ship = any(k in full for k in ("mien phi van chuyen", "freeship"))
    has_free = any(k in full for k in ("mien phi", "dung thu", "0 dong", "0d"))
    has_hb = "hoc bong" in full
    has_fix = bool(re.search(r"giam\s*\d+[.,]?\d*\s*(k|d|vnd)", full))

    promises = []
    if has_m1t1:
        promises.append("Mua 1 tặng 1 / tặng kèm")
    if has_pct:
        promises.append("Giảm giá theo %")
    if has_fix:
        promises.append("Giảm giá số tiền cố định")
    if has_ship:
        promises.append("Miễn phí vận chuyển")
    if has_free and not has_ship:
        promises.append("Dùng thử / miễn phí")
    if has_hb:
        promises.append("Học bổng / ưu đãi tổ chức")
    if not promises and any(k in full for k in ("uu dai", "khuyen mai", "deal", "voucher")):
        promises.append("Giá đặc biệt / bảng giá")
    has_offer = len(promises) > 0
    if not has_offer:
        promises = [M.NO_OFFER]

    conds = []
    if has_offer:
        if any(k in full for k in ("hom nay", "tuan", "thu ", "ngay", "thang", "cuoi tuan", "thoi gian")):
            conds.append("Thời gian")
        if any(k in full for k in ("don tu", "toi thieu", "size ", "tu 2", "200k", "hoa don tu")):
            conds.append("Mức tối thiểu mua")
        if any(k in full for k in ("suat", "gioi han", "dau tien", "so luong", "co han")):
            conds.append("Số lượng")
        if not conds:
            conds = ["Không thấy điều kiện"]
    else:
        conds = [M.NA_COND]

    chans = []
    if cta:
        chans.append("Nút CTA")
    if "hotline" in full or re.search(r"\b(?:1900|1800|0\d{8,10})\b", full):
        chans.append("Hotline")
    if dl or ".vn" in full or ".com" in full or "http" in full:
        chans.append("Website")
    if any(k in full for k in ("nhan tin", "inbox", "zalo", "messenger")):
        chans.append("Nhắn tin")
    if not chans:
        chans = ["Không thấy"]

    comp = (
        M.NA_COND
        if not has_offer
        else ("Đủ" if conds[0] != "Không thấy điều kiện" and chans[0] != "Không thấy" else "Thiếu 1 phần")
    )

    pt_len = "Ngắn (<3 dòng)" if len(pt) < 120 else ("Trung bình (3-5 dòng)" if len(pt) < 260 else "Dài (>5 dòng)")
    return {
        "language": inp.get("language") or "vi",
        "layer1": {
            "topic": topic,
            "sentiments": sentiments,
            "strategies": ["Literal"],
            "symbolism": [],
            "action_reason": {
                "action": cta or "Tìm hiểu sản phẩm",
                "reason": hl or (pt[:90] if pt else "Thông tin ưu đãi từ bài quảng cáo"),
            },
        },
        "layer2": {
            "overall": l2,
            "by_field": by_field,
            "hard_pairs": None,
            "missing_label": False,
            "wanted_label": None,
            "evidence": (pt or hl or ti)[:160] or None,
            "notes": "Dự đoán rule offline",
        },
        "layer3": {
            "format": "Ảnh đơn",
            "grid_layout": "1_khung",
            "so_anh_con": 1,
            "aspect_ratio": "1:1 (vuông)",
            "layout_type": "Sản phẩm ở trung tâm",
            "visual_style": "Poster quảng cáo thương mại chuẩn bố cục 3x3",
            "color_palette": ["#1E3A8A", "#F59E0B", "#FFFFFF"],
            "components": {"logo": True, "product": True, "human": False, "overlay_text": bool(ti)},
            "positions": {"logo": "Trên-Trái", "product": "Giữa-Giữa", "text_block": "Trên-Giữa" if ti else "Không có"},
            "focal_element": "Sản phẩm trung tâm",
            "text_ratio": "<20%" if ti else "Không có chữ",
            "text_fields": {
                "primary": {
                    "role": "Không thấy" if not pt else ("Nêu offer" if has_offer else "Kể chuyện / giới thiệu"),
                    "length": pt_len,
                    "truncated": "Có" if "..." in pt else "Không",
                },
                "headline": {"role": "Không thấy" if not hl else ("Nêu offer" if has_offer else "Mô tả tính năng")},
                "description": {"role": "Không thấy" if not ds else "Mô tả tính năng"},
            },
            "notes": None,
        },
        "layer4": {
            "has_offer": has_offer,
            "promise_types": promises[:3],
            "promise_text": (hl or pt[:100]) if has_offer else None,
            "price": None,
            "conditions": conds[:2],
            "conditions_text": None,
            "how_to_get": {"channels": chans[:2], "cta_text": cta or None, "link": dl or None},
            "completeness": comp,
            "evidence": (pt or hl)[:120] or None,
            "notes": None,
        },
    }


def ghep(inp: dict, pred: dict) -> dict:
    ad = {
        "schema_version": M.SCHEMA_VERSION,
        "id": inp.get("id", "QC"),
        "status": "draft",
        "split": inp.get("split", "unassigned"),
        "meta": {
            "advertiser": inp.get("advertiser"),
            "language": pred.get("language") or inp.get("language") or "vi",
            "library_id": None,
            "start_date": None,
        },
        "creative": {
            "image_file": inp.get("image_file"),
            "primary_text": inp.get("primary_text"),
            "headline": inp.get("headline"),
            "description": inp.get("description"),
            "cta": inp.get("cta"),
            "display_link": inp.get("display_link"),
            "text_in_image": inp.get("text_in_image"),
            "notes": None,
        },
        "layer1": pred["layer1"],
        "layer2": pred["layer2"],
        "layer3": pred["layer3"],
        "layer4": pred["layer4"],
    }
    return M.dam_bao_nhat_quan_4_lop(ad)


def _tao_prompt_mo_xe_text(inp: dict) -> str:
    return (
        "Hãy phân tích mẫu quảng cáo Facebook sau thành đúng JSON cấu trúc 4 lớp (gồm các khóa: language, layer1, layer2, layer3, layer4) "
        "theo đúng enum của lược đồ v1.0.\n"
        f"Dữ liệu: {json.dumps(inp, ensure_ascii=False)}\n"
        f"L1_TOPIC={M.L1_TOPIC}\nL1_SENTIMENT={M.L1_SENTIMENT}\nL1_STRATEGY={M.L1_STRATEGY}\n"
        f"L2_STRATEGY={M.L2_STRATEGY}\nENUMS={json.dumps(M.ENUMS, ensure_ascii=False)}"
    )


def chay_api(
    inp: dict,
    schema: dict,
    provider: str,
    model: str,
    img_dir: str = "images",
    luu_tho_dir: str | None = None,
    retries: int = 2,
):
    prompt = _tao_prompt_mo_xe_text(inp)
    img_path = None
    if inp.get("image_file"):
        cand = Path(inp["image_file"])
        if not cand.exists():
            cand = Path(img_dir) / Path(inp["image_file"]).name
        if cand.exists():
            img_path = cand

    history = []
    errs = []
    for _ in range(retries + 1):
        txt = goi_llm_da_phuong_thuc(provider, model, prompt, image_path=img_path, history=history)
        if luu_tho_dir:
            os.makedirs(luu_tho_dir, exist_ok=True)
            Path(luu_tho_dir, f"{inp['id']}.json").write_text(txt, encoding="utf-8")
        try:
            pred = trich_json(txt)
            ad = ghep(inp, pred)
            errs = []
            kt.validate(ad, schema, ad["id"], errs)
            r_err, _ = kt.check_rules(ad)
            errs += r_err
            if not errs:
                return ad, []
        except Exception as ex:
            errs = [str(ex)]
        history += [
            {"role": "assistant", "content": txt},
            {"role": "user", "content": "JSON chưa hợp lệ theo schema/rules, hãy sửa lại toàn bộ:\n- " + "\n- ".join(errs)},
        ]
    return None, errs


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description="Mổ xẻ quảng cáo Facebook thành cấu trúc 4 lớp + 5 ô chữ")
    parser.add_argument("--mode", choices=["api", "rule", "prompt", "ingest"], default="api")
    parser.add_argument("--anh", help="Đường dẫn ảnh quảng cáo gốc")
    parser.add_argument("--id", default=None, help="Mã quảng cáo")
    parser.add_argument("--tap", choices=["tune", "test", "all"], default=None, help="Chạy trên tập dữ liệu chuẩn")
    parser.add_argument("--chuan", default="du_lieu_chuan_v1.json")
    parser.add_argument("--schema", default="schema_quang_cao_v1.json")
    parser.add_argument("--primary", default=None)
    parser.add_argument("--headline", default=None)
    parser.add_argument("--description", default=None)
    parser.add_argument("--cta", default=None)
    parser.add_argument("--display-link", default=None)
    parser.add_argument("--prompt-dir", default="prompts_mo_xe")
    parser.add_argument("--ra", default=None, help="Đường dẫn file JSON đầu ra")
    parser.add_argument("--tom-tat", action="store_true", help="In tóm tắt kết quả")
    args = parser.parse_args()

    if args.tap:
        gold = json.loads((ROOT / args.chuan).read_text(encoding="utf-8"))
        schema = json.loads((ROOT / args.schema).read_text(encoding="utf-8"))
        items = [x for x in gold if args.tap == "all" or x.get("split") == args.tap]
        out_list = []
        valid = 0
        for item in items:
            inp = lay_dau_vao(item)
            ad = ghep(inp, du_doan_rule(inp))
            e = []
            kt.validate(ad, schema, ad["id"], e)
            r_err, _ = kt.check_rules(ad)
            if not (e + r_err):
                valid += 1
            out_list.append(ad)
        out_p = Path(args.ra or "du_doan_rule.json")
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(out_list, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Hợp lệ: {valid}/{len(items)}")
        return

    if not args.anh:
        parser.error("Cần truyền --anh (hoặc --tap).")

    img_p = Path(args.anh)
    if not img_p.is_absolute():
        img_p = (ROOT / img_p).resolve()
    qc_id = args.id or img_p.stem.upper()

    if args.mode == "prompt":
        p_dir = Path(args.prompt_dir)
        if not p_dir.is_absolute():
            p_dir = ROOT / p_dir
        p_dir.mkdir(parents=True, exist_ok=True)
        prompt_txt = _tao_prompt_mo_xe_text({
            "id": qc_id,
            "image_file": img_p.name,
            "primary_text": args.primary,
            "headline": args.headline,
            "description": args.description,
            "cta": args.cta,
            "display_link": args.display_link,
        })
        out_txt = p_dir / f"{qc_id}.txt"
        out_txt.write_text(prompt_txt, encoding="utf-8")
        print(f"Đã ghi prompt mổ xẻ vào {out_txt}")
        return

    if not args.ra:
        parser.error("Cần truyền --ra.")
    out_p = Path(args.ra)
    if not out_p.is_absolute():
        out_p = (ROOT / out_p).resolve()

    if args.mode == "rule" and any(
        x is not None for x in (args.primary, args.headline, args.description, args.cta, args.display_link)
    ):
        schema = json.loads((ROOT / args.schema).read_text(encoding="utf-8"))
        inp = {
            "id": qc_id,
            "split": "test",
            "advertiser": None,
            "language": "vi",
            "image_file": img_p.name,
            "primary_text": args.primary,
            "headline": args.headline,
            "description": args.description,
            "cta": args.cta,
            "display_link": args.display_link,
            "text_in_image": None,
        }
        ad = ghep(inp, du_doan_rule(inp))
        e = []
        kt.validate(ad, schema, ad["id"], e)
        r_err, _ = kt.check_rules(ad)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps([ad], ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Hợp lệ: {1 if not (e + r_err) else 0}/1")
        print(f"LỚP 4: has_offer={ad['layer4']['has_offer']} | {ad['layer4']['promise_types']}")
        return

    try:
        if args.mode == "rule":
            import doc_anh_rule
            data, msg = doc_anh_rule.phan_tich_anh_rule(img_p, qc_id, out_p)
        else:
            data, msg = phan_tich_anh_api(img_p, qc_id, out_p)
        print(msg)
        if args.tom_tat:
            cr = data.get("creative") or {}
            print(f"  - Trang: {data.get('meta', {}).get('advertiser')}")
            print(f"  - Primary: {(cr.get('primary_text') or '')[:100]}")
            print(f"  - Headline: {cr.get('headline')} | CTA: {cr.get('cta')} | Link: {cr.get('display_link')}")
    except Exception as exc:
        print(f"LỖI MỔ XẺ ({args.mode}): {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()