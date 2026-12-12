#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""DỰNG LẠI QUẢNG CÁO TỪ BỘ KHUNG & BỘ SINH QUẢNG CÁO MỚI (v1.1)
Yêu cầu đề tài: Từ bộ khung của một quảng cáo đang chạy tốt, dựng một hoặc nhiều mẫu MỚI
giữ đúng cấu trúc 4 lớp, còn hình ảnh và câu chữ hoàn toàn mới.

Công cụ thực hiện trọn gói 5 bước:
  1. Rút gọn bộ khung: CHỈ giữ cấu trúc (cảm xúc, chiến thuật, vai trò các ô chữ, loại offer, bố cục);
     BỎ toàn bộ câu chữ gốc, giá, thương hiệu và ví dụ cụ thể.
  2. Bộ sinh quảng cáo mới: Sinh 1 hoặc nhiều phương án (--so-phuong-an) cho 5 ô chữ + chữ trên ảnh
     + mô tả ảnh (image_brief) theo sản phẩm mới (hỗ trợ: khung | rule | prompt | ingest | api).
     Có vòng lặp tự động sửa lỗi nếu AI viết lệch cấu trúc hoặc dính sao chép.
  3. Xuất bản vẽ khung bố cục (khung_bo_cuc.svg), prompt tạo ảnh (prompt_anh.txt) và trang xem trước
     trực quan (xem_truoc.html) mở trực tiếp trên trình duyệt.
  4. Kiểm định 3 tầng: (a) chống sao chép so với chữ & thương hiệu gốc, (b) kiểm tra độ dài/vai trò/offer
     theo khung, (c) vòng kín: mổ xẻ ngược quảng cáo mới và đo độ khớp với khung gốc.
  5. Hỗ trợ chạy hàng loạt nhiều bộ khung (--ids QC01,QC04,QC06 hoặc --tap tune) để xuất bộ sưu tập
     bo_suu_tap_quang_cao_moi.json phục vụ đánh giá.
"""

import argparse
import difflib
import html
import json
import os
import re
import sys
import textwrap
import unicodedata
import urllib.error
import urllib.request
from pathlib import Path

import cau_truc_du_lieu as M
import kiem_tra_du_lieu as kt
import mo_xe as MX

try:
    from doc_anh_rule import chuan_hoa_chinh_ta_viet as _chuan_hoa_viet
except Exception:
    def _chuan_hoa_viet(s: str) -> str:
        return re.sub(r"\s+", " ", (s or "")).strip()

ROOT = Path(__file__).resolve().parent

DEF_L2_DEFAULT = {
    "Reciprocity": "Tặng quà, miễn phí, ưu đãi hoặc giá trị cho trước để tạo thiện cảm đáp lại.",
    "Scarcity": "Nhấn mạnh giới hạn thời gian, số lượng suất hoặc cơ hội hiếm có.",
    "Authority": "Dựa vào chuyên gia, giải thưởng, chứng nhận, báo chí hoặc đối tác uy tín.",
    "Social proof": "Dẫn chứng số đông người dùng, đánh giá thực tế, lượt mua hoặc cộng đồng.",
    "Trustworthiness": "Cam kết minh bạch, bảo hành, hoàn tiền, nguồn gốc rõ ràng.",
    "Concreteness": "Đưa con số, tỷ lệ %, mốc thời gian, thông số hoặc lợi ích cụ thể.",
    "Eager": "Khơi gợi sự háo hức, trải nghiệm hấp dẫn, ngon miệng hoặc cảm giác mong muốn ngay.",
    "Foot in the door": "Mời thực hiện bước nhỏ dễ dàng trước (nhắn tin, bình luận, nhận tư vấn).",
    "Unclear": "Chưa đủ thông tin rõ ràng để xác định chiến thuật.",
}

SYSTEM_DL = (
    "Bạn là chuyên gia sáng tạo quảng cáo Facebook theo khung cấu trúc. "
    "Bạn nhận BỘ KHUNG (chỉ gồm cấu trúc 4 lớp) của một quảng cáo và thông tin sản phẩm mới, "
    "rồi viết nội dung HOÀN TOÀN MỚI giữ đúng cấu trúc đó. "
    "Bạn chỉ trả về đúng MỘT đối tượng JSON hợp lệ, không giải thích, không markdown."
)
DO_DAI = {
    "Ngắn (<3 dòng)": (10, 140),
    "Trung bình (3-5 dòng)": (90, 340),
    "Dài (>5 dòng)": (240, 750),
}
TI_LE = {
    "1:1 (vuông)": 1.0,
    "4:5 (dọc)": 0.8,
    "9:16 (dọc đứng)": 0.5625,
    "1.91:1 (ngang)": 1.91,
}
O_CHU = ["primary_text", "headline", "description"]


def _bo_dau_tieng_viet(s: str) -> str:
    s = (s or "").replace("đ", "d").replace("Đ", "D")
    s = unicodedata.normalize("NFD", s)
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", s).strip().lower()


def _nap_env():
    if hasattr(MX, "nap_env_neu_co"):
        MX.nap_env_neu_co(ROOT)
    elif hasattr(MX, "nap_env"):
        MX.nap_env()


def _lay_gemini_key() -> str:
    raw = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or ""
    if hasattr(MX, "lam_sach_api_key"):
        return MX.lam_sach_api_key(raw)
    return raw.strip().strip('"').strip("'")


def _chon_nha_cung_cap(pref: str) -> str | None:
    if hasattr(MX, "chon_nha_cung_cap"):
        return MX.chon_nha_cung_cap(pref)
    if pref in ("auto", "gemini") and _lay_gemini_key():
        return "gemini"
    return None


def _model_mac_dinh(provider: str) -> str:
    if hasattr(MX, "model_mac_dinh"):
        return MX.model_mac_dinh(provider)
    return os.environ.get("MO_HINH") or "gemini-2.5-flash"


def _goi_llm_json(provider: str, model: str, prompt: str, history: list[dict] | None = None, system: str = SYSTEM_DL) -> str:
    if hasattr(MX, "goi_llm_da_phuong_thuc"):
        return MX.goi_llm_da_phuong_thuc(provider, model, prompt, history=history, max_tokens=3000, system=system)

    api_key = _lay_gemini_key()
    if not api_key:
        raise RuntimeError("Chưa thiết lập GEMINI_API_KEY.")

    contents = [{"role": "user", "parts": [{"text": system + "\n\n" + prompt}]}]
    for msg in (history or []):
        role = "model" if msg.get("role") == "assistant" else "user"
        contents.append({"role": role, "parts": [{"text": str(msg.get("content") or "")}]})

    url = MX.tao_gemini_url(model, api_key) if hasattr(MX, "tao_gemini_url") else (
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    )
    payload = {
        "contents": contents,
        "generationConfig": {"temperature": 0.4, "responseMimeType": "application/json"},
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=50) as resp:
        raw_res = json.loads(resp.read().decode("utf-8"))
    parts = ((raw_res.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
    return "".join(p.get("text", "") for p in parts).strip()


# ------------------------------------------------------------------ 1. Nạp & rút gọn bộ khung
def tai_danh_sach_khung(path, ad_ids=None, tap=None):
    """Nạp 1 hoặc nhiều quảng cáo làm khung từ file JSON (hỗ trợ cả dict đơn lẫn list)."""
    if not os.path.exists(path):
        sys.exit(f"Không tìm thấy file khung: {path}")
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict):
        data = [data]
    if not data:
        sys.exit(f"{path} không có quảng cáo nào")

    if ad_ids:
        wanted = [i.strip() for i in ad_ids.split(",") if i.strip()]
        by_id = {a["id"]: a for a in data}
        thieu = [i for i in wanted if i not in by_id]
        if thieu:
            sys.exit(f"Không thấy ID {thieu} trong {path}. Các ID hiện có: {list(by_id.keys())[:20]}")
        return [by_id[i] for i in wanted]

    if tap and tap != "all":
        ds = [a for a in data if a.get("split") == tap]
        if ds:
            return ds

    return [data[0]]


def tai_khung(path, ad_id=None):
    return tai_danh_sach_khung(path, ad_ids=ad_id)[0]


def rut_gon_khung(ad):
    """Chỉ giữ cấu trúc 4 lớp, loại bỏ toàn bộ câu chữ, giá và thương hiệu gốc."""
    ad = M.dam_bao_nhat_quan_4_lop(dict(ad))
    l1, l2, l3, l4 = ad["layer1"], ad["layer2"], ad["layer3"], ad["layer4"]
    tf = l3["text_fields"]
    return {
        "ngon_ngu_goc": ad["meta"]["language"],
        "lop1": {
            "cam_xuc_nguoi_xem": l1["sentiments"],
            "thu_phap_hinh_anh": l1["strategies"],
        },
        "lop2": {
            "chien_luoc_tong_the": l2["overall"],
            "chien_luoc_theo_o": {
                k: (v["strategies"] if v["status"] == "labeled" else v["status"])
                for k, v in l2["by_field"].items()
            },
        },
        "lop3": {
            "dang": l3["format"],
            "kieu_luoi_anh": l3.get("grid_layout") or "1_khung",
            "so_anh_con": int(l3.get("so_anh_con") or 1),
            "ti_le_khung": l3["aspect_ratio"],
            "kich_thuoc_media": l3.get("kich_thuoc_media") or {"width": 896, "height": 1120, "exact_ratio": 0.8},
            "kieu_bo_cuc": l3["layout_type"],
            "thanh_phan": l3["components"],
            "vi_tri": l3["positions"],
            "ti_le_chu_tren_anh": l3["text_ratio"],
            "o_chu": {
                "primary_text": {
                    "vai_tro": tf["primary"]["role"],
                    "do_dai": tf["primary"]["length"],
                },
                "headline": {"vai_tro": tf["headline"]["role"]},
                "description": {"vai_tro": tf["description"]["role"]},
            },
        },
        "lop4": {
            "co_offer": l4["has_offer"],
            "loai_uu_dai": l4["promise_types"],
            "loai_dieu_kien": l4["conditions"],
            "kenh_nhan": l4["how_to_get"]["channels"],
            "du_3_phan": l4["completeness"],
        },
    }


def _cac_chu_goc(ad):
    """Thu thập toàn bộ văn bản & tên hãng của mẫu gốc để kiểm tra chống sao chép."""
    goc = [ad["creative"].get(k) for k in ("primary_text", "headline", "description", "text_in_image")]
    goc.append(ad["layer4"].get("promise_text"))
    adv = (ad.get("meta") or {}).get("advertiser") or ""
    adv_clean = re.sub(r"\(.*?\)", "", adv).strip()
    if adv_clean:
        goc.append(adv_clean)
    return [x for x in goc if x]


# ------------------------------------------------------------------ 2. Sinh nội dung mới (Prompt / AI / Rule offline)
def tao_prompt_dung_lai(khung, san_pham, ngon_ngu, goc_bien_the=1):
    def_l2 = getattr(MX, "DEF_L2", DEF_L2_DEFAULT)
    defs = "\n".join(f"  {k}: {v}" for k, v in def_l2.items())
    do_dai = khung["lop3"]["o_chu"]["primary_text"]["do_dai"]
    lo, hi = DO_DAI.get(do_dai, (10, 400))
    huong_tiep_can = [
        "Tập trung trực diện vào lợi ích thực tế và sự rõ ràng cho khách hàng.",
        "Tập trung vào trải nghiệm sử dụng, cảm giác gầnDefaults và lời kêu gọi hành động tự nhiên.",
        "Tập trung vào điểm khác biệt nổi bật và tính cấp bách/hành động ngay.",
    ][(goc_bien_the - 1) % 3]

    return f"""Hãy viết một quảng cáo Facebook MỚI (Phương án #{goc_bien_the}) cho sản phẩm dưới đây, GIỮ ĐÚNG BỘ KHUNG nhưng KHÔNG dùng lại bất kỳ câu chữ nào của quảng cáo gốc.

SẢN PHẨM / THƯƠNG HIỆU MỚI (do người dùng cung cấp):
{san_pham}

NGÔN NGỮ VIẾT: {ngon_ngu}
GÓC TIẾP CẬN VIẾT BÀI: {huong_tiep_can}

BỘ KHUNG CẦN GIỮ:
{json.dumps(khung, ensure_ascii=False, indent=2)}

ĐỊNH NGHĨA CÁC CHIẾN LƯỢC (để thể hiện đúng):
{defs}

YÊU CẦU BẮT BUỘC:
- Mỗi ô chữ phải thể hiện ĐÚNG chiến lược ghi ở 'chien_luoc_theo_o' và đúng 'vai_tro'.
  + Ô có giá trị 'not_visible' hoặc vai trò 'Không thấy' -> BẮT BUỘC để null.
  + Ô 'duplicate' hoặc vai trò 'Lặp lại ô khác' -> để null.
  + Ô 'none' -> viết tự nhiên theo đúng vai trò, không cố nhồi từ khóa chiến lược.
- Giữ đúng loại ưu đãi, loại điều kiện và kênh nhận của 'lop4':
  + Nếu co_offer=true: thể hiện đúng 'loai_uu_dai', 'loai_dieu_kien' và 'kenh_nhan' theo SẢN PHẨM MỚI (nếu sản phẩm mới chưa nêu số liệu cụ thể, có thể đặt mức ưu đãi minh họa hợp lý và đặt 'gia_dinh': true).
  + Nếu co_offer=false: KHÔNG được bịa thêm giảm giá, tặng quà hay khuyến mãi; đặt 'noi_dung_offer.hua_gi' = null.
- Độ dài primary_text BẮT BUỘC nằm trong khoảng {lo}-{hi} ký tự. Headline ngắn dưới 60 ký tự. Description ngắn dưới 120 ký tự.
- 'cta': chữ nút kiểu Facebook (Mua ngay, Đặt hàng ngay, Tìm hiểu thêm, Gửi tin nhắn, Đăng ký, Tải xuống, Xem chi tiết, Thích Trang) khớp với 'kenh_nhan'.
- 'text_in_image': danh sách các cụm chữ ngắn hiển thị trên ảnh nếu 'thanh_phan.overlay_text' = true; nếu 'thanh_phan.overlay_text' = false thì BẮT BUỘC để [].
- 'image_brief': mô tả ảnh MỚI cần tạo, bám sát bố cục, tỉ lệ khung và các thành phần trong 'lop3'. Tuyệt đối không dùng logo, nhân vật hay tên thương hiệu của quảng cáo khác.

TRẢ VỀ ĐÚNG MỘT JSON:
{{
  "primary_text": "...|null",
  "headline": "...|null",
  "description": "...|null",
  "cta": "...",
  "display_link": "...|null",
  "text_in_image": ["..."],
  "image_brief": {{
    "chu_the": "...",
    "phong_cach": "...",
    "mau_sac": "...",
    "ghi_chu_bo_cuc": "..."
  }},
  "noi_dung_offer": {{
    "hua_gi": "...|null",
    "dieu_kien": "...|null",
    "cach_nhan": "...|null",
    "gia_dinh": false
  }},
  "bang_chung": {{
    "<tên chiến lược>": "cụm chữ dùng để thể hiện"
  }}
}}
"""


def _trich_ten_va_link(san_pham):
    """Tách tên sản phẩm ngắn và tạo display_link sạch (khử dấu tiếng Việt chuẩn)."""
    s = (san_pham or "Sản phẩm mới").strip()
    parts = [p.strip() for p in re.split(r"[,;\n]+", s) if p.strip()]
    ten = parts[0] if parts else s[:45]
    chi_tiet = ", ".join(parts[1:]) if len(parts) > 1 else ""
    slug = re.sub(r"[^a-z0-9]+", "", _bo_dau_tieng_viet(ten))[:18] or "sanphammoi"
    return ten, chi_tiet, f"{slug}.vn"


def sinh_noi_dung_rule(khung, san_pham, bien_the=1):
    """Bộ sinh baseline offline theo khung cấu trúc (không cần API key, dùng để test pipeline)."""
    ten, chi_tiet, link = _trich_ten_va_link(san_pham)
    l2_o = khung["lop2"]["chien_luoc_theo_o"]
    l3 = khung["lop3"]
    l4 = khung["lop4"]
    tf = l3["o_chu"]
    co_offer = l4["co_offer"]
    loai_uu_dai = l4["loai_uu_dai"]
    dieu_kien = l4["loai_dieu_kien"]
    kenh = l4["kenh_nhan"]

    offer_str = ""
    dk_str = ""
    if co_offer:
        u0 = loai_uu_dai[0] if loai_uu_dai else "Ưu đãi đặc biệt"
        if "Mua 1 tặng 1" in u0:
            offer_str = f"Ưu đãi mua 1 tặng 1 dành riêng cho {ten}"
        elif "Giảm giá theo %" in u0:
            offer_str = f"Giảm ngay 25% khi đặt {ten}"
        elif "Giảm giá số tiền cố định" in u0:
            offer_str = f"Giảm trực tiếp 50.000đ (giá gốc 250.000đ) cho {ten}"
        elif "Miễn phí vận chuyển" in u0:
            offer_str = f"Miễn phí vận chuyển tận nơi cho {ten}"
        elif "Trả góp" in u0:
            offer_str = f"Sở hữu {ten} với chính sách trả góp 0% nhẹ nhàng"
        elif "Bảo hành" in u0:
            offer_str = f"Cam kết bảo hành 12 tháng và hoàn tiền nếu chưa hài lòng về {ten}"
        else:
            offer_str = f"Nhận ngay ưu đãi đặc biệt khi trải nghiệm {ten}"

        if chi_tiet:
            offer_str += f" ({chi_tiet})"

        if "Thời gian" in dieu_kien and "Mức tối thiểu mua" in dieu_kien:
            dk_str = "Áp dụng từ Thứ 3 đến Thứ 5 hàng tuần cho đơn từ 2 sản phẩm trở lên."
        elif "Thời gian" in dieu_kien:
            dk_str = "Chương trình áp dụng có thời hạn đến hết cuối tuần này."
        elif "Mức tối thiểu mua" in dieu_kien:
            dk_str = "Áp dụng cho đơn hàng từ 2 sản phẩm hoặc từ 200.000đ trở lên."
        elif "Kênh đặt hàng bắt buộc" in dieu_kien:
            dk_str = "Chỉ áp dụng khi đặt trực tiếp qua kênh chính thức bên dưới."
        else:
            dk_str = "Số lượng ưu đãi giới hạn trong đợt mở bán này."

    if "Nhắn tin" in kenh:
        cta = "Gửi tin nhắn"
    elif "Ứng dụng" in kenh:
        cta = "Tải xuống"
    elif "Website" in kenh:
        cta = "Tìm hiểu thêm"
    else:
        cta = "Đặt hàng ngay" if co_offer else "Xem chi tiết"

    do_dai = tf["primary_text"]["do_dai"]
    lo, hi = DO_DAI.get(do_dai, (40, 320))
    mo_dau = [
        f"Khám phá {ten} — lựa chọn mới được thiết kế chỉn chu cho nhu cầu mỗi ngày của bạn.",
        f"Trải nghiệm sự khác biệt cùng {ten} với chất lượng hoàn thiện tỉ mỉ và dịch vụ tận tâm.",
        f"Dành cho bạn đang tìm kiếm giải pháp tối ưu: {ten} đã chính thức ra mắt.",
    ][(bien_the - 1) % 3]

    if do_dai == "Ngắn (<3 dòng)":
        pt = f"{offer_str}. {cta} ngay hôm nay!" if co_offer else f"{ten} — chất lượng chuẩn mực. {cta}!"
    elif do_dai == "Trung bình (3-5 dòng)":
        if co_offer:
            pt = f"{mo_dau} {offer_str}. {dk_str} Nhấn {cta.lower()} để được tư vấn và giữ suất ưu đãi sớm nhất!"
        else:
            pt = f"{mo_dau} {chi_tiet + '. ' if chi_tiet else ''}Chúng tôi cam kết minh bạch thông tin, hỗ trợ nhanh chóng và đồng hành lâu dài cùng khách hàng."
    else:
        if co_offer:
            pt = (
                f"{mo_dau} Không chỉ chú trọng vào độ bền và tính thẩm mỹ trong từng chi tiết, "
                f"chúng tôi còn mang đến chính sách hỗ trợ rõ ràng để bạn an tâm lựa chọn. "
                f"Đặc biệt trong đợt này: {offer_str}. {dk_str} "
                f"Hãy để lại thông tin hoặc nhấn {cta.lower()} ngay hôm nay để nhận tư vấn chi tiết!"
            )
        else:
            pt = (
                f"{mo_dau} {chi_tiet + '. ' if chi_tiet else ''}"
                f"Mỗi phiên bản đều được kiểm tra kỹ lưỡng trước khi đến tay người dùng, "
                f"mang lại cảm giác tin cậy, tiện lợi và phù hợp với nhiều phong cách sử dụng khác nhau. "
                f"Ghé thăm kênh chính thức hoặc nhấn {cta.lower()} để khám phá đầy đủ thông tin chi tiết!"
            )

    while len(pt) < lo:
        pt += f" Khám phá thêm thông tin chính thức tại {link}."
    if len(pt) > hi:
        pt = pt[: hi - 3].rsplit(" ", 1)[0] + "..."

    def _co_o(k):
        return l2_o[k] not in ("not_visible", "duplicate") and tf[k]["vai_tro"] not in ("Không thấy", "Lặp lại ô khác")

    headline = None
    if _co_o("headline"):
        headline = (f"{ten.upper()} - ƯU ĐÃI GIỚI HẠN" if co_offer else f"{ten.upper()} - KHÁM PHÁ NGAY")[:58]

    description = None
    if _co_o("description"):
        description = (
            f"{dk_str} Đặt nhanh tại {link}." if co_offer else f"Thông tin chính thức và hỗ trợ trực tuyến từ {ten}."
        )[:115]

    text_in_image = []
    if l3["thanh_phan"].get("overlay_text"):
        text_in_image = [ten.upper()[:24], ("ƯU ĐÃI HÔM NAY" if co_offer else "PHIÊN BẢN MỚI")]

    return {
        "primary_text": _chuan_hoa_viet(pt),
        "headline": _chuan_hoa_viet(headline) if headline else None,
        "description": _chuan_hoa_viet(description) if description else None,
        "cta": cta,
        "display_link": link if ("Website" in kenh or headline or description) else None,
        "text_in_image": [_chuan_hoa_viet(t) for t in text_in_image if t],
        "image_brief": {
            "chu_the": f"Sản phẩm {ten} đặt nổi bật theo bố cục {l3['kieu_bo_cuc']}",
            "phong_cach": "Ảnh quảng cáo thương mại sắc nét, ánh sáng tự nhiên, hiện đại",
            "mau_sac": "Tông màu hài hòa, tương phản rõ giữa chủ thể và nền",
            "ghi_chu_bo_cuc": f"Tỉ lệ {l3['ti_le_khung']}, sản phẩm ở {l3['vi_tri']['product']}",
        },
        "noi_dung_offer": {
            "hua_gi": offer_str if co_offer else None,
            "dieu_kien": dk_str if co_offer else None,
            "cach_nhan": ", ".join(kenh),
            "gia_dinh": bool(co_offer and not chi_tiet),
        },
        "bang_chung": {s: ten for s in khung["lop2"]["chien_luoc_tong_the"]},
    }


# ------------------------------------------------------------------ 3. Vẽ khung bố cục SVG & Prompt tạo ảnh & HTML xem trước
def _o_luoi(pos):
    m = {"Trên": 0, "Giữa": 1, "Dưới": 2}
    c = {"Trái": 0, "Giữa": 1, "Phải": 2}
    if "-" not in (pos or ""):
        return None
    r, cc = pos.split("-", 1)
    return (c.get(cc), m.get(r)) if r in m and cc in c else None


def ve_khung_svg(khung, creative, tieu_de=""):
    l3 = khung["lop3"]
    tp = l3["thanh_phan"]
    vt = l3["vi_tri"]
    tf = l3["o_chu"]
    ratio = TI_LE.get(l3["ti_le_khung"], 1.0)
    mw = 500.0
    mh = mw / ratio
    if mh > 620:
        mh = 620.0
        mw = mh * ratio
    W = 560.0
    mx = (W - mw) / 2

    def wrap(t, n, maxl):
        return textwrap.wrap(t or "", n)[:maxl]

    pt_lines = wrap(creative.get("primary_text") or "[Primary text mới sẽ nằm ở đây]", 62, 6)
    y0 = 70 + 18 * len(pt_lines) + 12

    co_hl = bool(creative.get("headline")) or tf["headline"]["vai_tro"] not in ("Không thấy", "Lặp lại ô khác")
    co_ds = bool(creative.get("description")) or tf["description"]["vai_tro"] not in ("Không thấy", "Lặp lại ô khác")
    co_dl = bool(creative.get("display_link")) or co_hl or co_ds
    footer_h = 68 if (co_hl or co_ds) else 52
    H = y0 + mh + footer_h + 44
    e = html.escape

    o = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W:.0f}" height="{H:.0f}" viewBox="0 0 {W:.0f} {H:.0f}" font-family="Arial, Helvetica, sans-serif">',
        f'<rect width="{W:.0f}" height="{H:.0f}" fill="#f0f2f5"/><rect x="8" y="8" width="{W-16:.0f}" height="{H-16:.0f}" rx="8" fill="#fff" stroke="#ccd0d5"/>',
        '<circle cx="36" cy="38" r="16" fill="#dfe3e8"/><rect x="60" y="26" width="140" height="12" rx="4" fill="#dfe3e8"/>'
        '<text x="60" y="52" font-size="11" fill="#65676b">Được tài trợ · Khung mẫu mới</text>',
    ]
    for i, ln in enumerate(pt_lines):
        o.append(f'<text x="20" y="{74 + 18 * i}" font-size="13" fill="#1c1e21">{e(ln)}</text>')

    so_anh_con = int(l3.get("so_anh_con") or 1)
    kieu_luoi = str(l3.get("kieu_luoi_anh") or "1_khung")
    if so_anh_con > 1:
        o.append(f'<rect x="{mx:.0f}" y="{y0:.0f}" width="{mw:.0f}" height="{mh:.0f}" fill="#ffffff" stroke="#8d949e"/>')
        gap = 5.0
        sub_rects = []
        if kieu_luoi == "2_tren_3_duoi" or so_anh_con >= 5:
            ht = (mh - gap) / 2
            wt = (mw - gap) / 2
            wb = (mw - 2 * gap) / 3
            sub_rects = [
                (mx, y0, wt, ht), (mx + wt + gap, y0, wt, ht),
                (mx, y0 + ht + gap, wb, ht), (mx + wb + gap, y0 + ht + gap, wb, ht), (mx + 2 * (wb + gap), y0 + ht + gap, wb, ht),
            ]
        elif kieu_luoi == "1_tren_2_duoi" or so_anh_con == 3:
            ht = (mh - gap) / 2
            wb = (mw - gap) / 2
            sub_rects = [(mx, y0, mw, ht), (mx, y0 + ht + gap, wb, ht), (mx + wb + gap, y0 + ht + gap, wb, ht)]
        elif so_anh_con == 2:
            wt = (mw - gap) / 2
            sub_rects = [(mx, y0, wt, mh), (mx + wt + gap, y0, wt, mh)]
        else:
            ht = (mh - gap) / 2
            wt = (mw - gap) / 2
            sub_rects = [
                (mx, y0, wt, ht), (mx + wt + gap, y0, wt, ht),
                (mx, y0 + ht + gap, wt, ht), (mx + wt + gap, y0 + ht + gap, wt, ht),
            ]
        for idx_s, (sx, sy, sw_i, sh_i) in enumerate(sub_rects, 1):
            o.append(f'<rect x="{sx:.0f}" y="{sy:.0f}" width="{sw_i:.0f}" height="{sh_i:.0f}" fill="#e9ebee" stroke="#b0b3b8"/>')
            o.append(f'<text x="{sx + 8:.0f}" y="{sy + 16:.0f}" font-size="10" font-weight="bold" fill="#4b5563">Ảnh con #{idx_s}</text>')
    else:
        o.append(f'<rect x="{mx:.0f}" y="{y0:.0f}" width="{mw:.0f}" height="{mh:.0f}" fill="#e9ebee" stroke="#8d949e"/>')
    cw, ch = mw / 3, mh / 3
    for i in (1, 2):
        o.append(f'<line x1="{mx + i * cw:.0f}" y1="{y0:.0f}" x2="{mx + i * cw:.0f}" y2="{y0 + mh:.0f}" stroke="#b0b3b8" stroke-dasharray="4 4"/>')
        o.append(f'<line x1="{mx:.0f}" y1="{y0 + i * ch:.0f}" x2="{mx + mw:.0f}" y2="{y0 + i * ch:.0f}" stroke="#b0b3b8" stroke-dasharray="4 4"/>')

    def hop(pos, w, h, fill, label, stroke="#444", top=False, dx=0.0, dy=0.0):
        cell = _o_luoi(pos)
        if pos == "Toàn khung / trải đều":
            cx, cy = mx + mw / 2 + dx, y0 + mh / 2 + dy
        elif cell and None not in cell:
            cx, cy = mx + (cell[0] + 0.5) * cw + dx, y0 + (cell[1] + 0.5) * ch + dy
        else:
            return
        x = min(max(cx - w / 2, mx + 4), mx + mw - w - 4)
        y = min(max(cy - h / 2, y0 + 4), y0 + mh - h - 4)
        o.append(f'<rect x="{x:.0f}" y="{y:.0f}" width="{w:.0f}" height="{h:.0f}" rx="6" fill="{fill}" fill-opacity="0.88" stroke="{stroke}"/>')
        o.append(f'<text x="{x + w / 2:.0f}" y="{(y + 15) if top else (y + h / 2 + 4):.0f}" font-size="11" font-weight="bold" text-anchor="middle" fill="#111">{e(label[:34])}</text>')

    has_prod = bool(tp.get("product"))
    has_hum = bool(tp.get("human"))
    if has_prod:
        hop(vt["product"], mw * 0.48, mh * 0.40, "#ffe08a", "SẢN PHẨM / ĐIỂM NHẤN", top=True, dx=(-22 if has_hum else 0))
    if has_hum:
        pos_h = vt["product"] if vt["product"] not in ("Không có", "Không rõ") else "Giữa-Phải"
        hop(pos_h, mw * 0.26, mh * 0.34, "#c9e4ff", "NGƯỜI", top=True, dx=(38 if has_prod else 0), dy=(10 if has_prod else 0))
    if tp.get("logo"):
        hop(vt["logo"], mw * 0.22, mh * 0.10, "#d4f1c5", "LOGO MỚI")
    if tp.get("overlay_text"):
        hh = {"<20%": 0.14, "20-50%": 0.26, ">50%": 0.42}.get(l3["ti_le_chu_tren_anh"], 0.2)
        txt = " / ".join(creative.get("text_in_image") or []) or "[chữ đè ảnh]"
        hop(vt["text_block"], mw * 0.82, mh * hh, "#ffd1dc", "CHỮ: " + txt)

    cap = f"Khung: {l3['dang']} · {l3['ti_le_khung']} · {l3['kieu_bo_cuc']} · chữ trên ảnh: {l3['ti_le_chu_tren_anh']}"
    o.append(f'<text x="{mx:.0f}" y="{y0 + mh + 16:.0f}" font-size="10" fill="#65676b">{e(cap)}</text>')

    yb = y0 + mh + 26
    o.append(f'<rect x="14" y="{yb:.0f}" width="{W - 28:.0f}" height="{footer_h:.0f}" rx="6" fill="#f7f8fa" stroke="#e4e6eb"/>')
    if co_dl:
        dl_txt = (creative.get("display_link") or "[display link]").upper()
        o.append(f'<text x="24" y="{yb + 16:.0f}" font-size="10" fill="#65676b">{e(dl_txt)}</text>')
    if co_hl:
        hl_txt = (creative.get("headline") or "[headline]")[:48]
        o.append(f'<text x="24" y="{yb + 35:.0f}" font-size="14" font-weight="bold" fill="#1c1e21">{e(hl_txt)}</text>')
    if co_ds:
        ds_txt = (creative.get("description") or "[description]")[:62]
        o.append(f'<text x="24" y="{yb + 53:.0f}" font-size="12" fill="#65676b">{e(ds_txt)}</text>')
    if not co_hl and not co_ds:
        o.append(f'<text x="24" y="{yb + 30:.0f}" font-size="12" fill="#65676b">(Không dùng Headline / Description theo khung)</text>')

    cta_txt = (creative.get("cta") or "[CTA]")[:16]
    o.append(
        f'<rect x="{W - 152:.0f}" y="{yb + (footer_h - 34) / 2:.0f}" width="128" height="34" rx="6" fill="#e4e6eb"/>'
        f'<text x="{W - 88:.0f}" y="{yb + (footer_h + 8) / 2:.0f}" font-size="13" font-weight="bold" text-anchor="middle" fill="#050505">{e(cta_txt)}</text>'
    )
    if tieu_de:
        o.append(f'<text x="20" y="{H - 10:.0f}" font-size="10" fill="#8d949e">{e(tieu_de)}</text>')
    o.append("</svg>")
    return "\n".join(o)


def tao_prompt_anh(khung, gen, san_pham):
    l3 = khung["lop3"]
    vt = l3["vi_tri"]
    tp = l3["thanh_phan"]
    b = (gen or {}).get("image_brief") or {}
    tx = (gen or {}).get("text_in_image") or []
    so_anh_con = int(l3.get("so_anh_con") or 1)
    kieu_luoi = str(l3.get("kieu_luoi_anh") or "1_khung")
    mo_ta_dang = (
        f"Album nhiều ảnh gồm {so_anh_con} ảnh con bố cục lưới '{kieu_luoi}' ngăn cách bằng rãnh trắng"
        if so_anh_con > 1
        else f"Ảnh đơn, kiểu bố cục: {l3['kieu_bo_cuc']}"
    )
    dong = [
        f"Quảng cáo Facebook ({mo_ta_dang}), tỉ lệ khung tổng {l3['ti_le_khung']}.",
        f"Sản phẩm / thương hiệu mới: {san_pham}",
        f"Chủ thể chính: {b.get('chu_the') or '[mô tả chủ thể]'}.",
        f"Phong cách hình ảnh: {b.get('phong_cach') or '[phong cách]'}. Màu sắc: {b.get('mau_sac') or '[màu sắc]'}.",
        f"Cảm xúc chủ đạo cần truyền tải: {', '.join(khung['lop1']['cam_xuc_nguoi_xem'])}.",
    ]
    dong.append(
        f"Điểm nhấn / sản phẩm đặt tại vùng {vt['product']} trên lưới bố cục 3x3."
        if tp.get("product")
        else "Không đặt sản phẩm làm điểm nhấn trung tâm."
    )
    if tp.get("human"):
        dong.append("Có người mẫu / khách hàng xuất hiện tự nhiên trong khung hình.")
    if tp.get("logo"):
        dong.append(f"Logo của thương hiệu MỚI đặt gọn ở vùng {vt['logo']}.")
    if tp.get("overlay_text"):
        dong.append(
            f"Khối chữ đè ảnh đặt ở vùng {vt['text_block']}, chiếm khoảng {l3['ti_le_chu_tren_anh']} diện tích ảnh, nội dung: "
            + (" | ".join(tx) if tx else "[chữ ngắn gọn trên ảnh]")
        )
    else:
        dong.append("Ảnh sạch, KHÔNG chèn chữ đè lên hình ảnh.")
    if b.get("ghi_chu_bo_cuc"):
        dong.append("Ghi chú bố cục bổ sung: " + b["ghi_chu_bo_cuc"])
    dong.append("Yêu cầu bản quyền: Thiết kế mới hoàn toàn, không sao chép bố cục đồ họa hay nhận diện của quảng cáo khác.")
    return "\n".join(dong)


def tao_html_xem_truoc(ad_id, san_pham, khung, gen, bao_cao, svg_str, prompt_anh):
    """Tạo trang HTML trực quan tổng hợp toàn bộ kết quả dựng lại để mở trên trình duyệt."""
    e = html.escape
    cr = {k: (gen or {}).get(k) for k in ("primary_text", "headline", "description", "cta", "display_link", "text_in_image")}
    rows_cr = "".join(
        f"<tr><th>{e(k)}</th><td>{e(json.dumps(v, ensure_ascii=False) if isinstance(v, list) else str(v))}</td></tr>"
        for k, v in cr.items()
    )
    sc = bao_cao.get("chong_sao_chep") or {}
    sc_badge = (
        '<span class="ok">ĐẠT (0% sao chép)</span>'
        if not any(v.get("nghi_sao_chep") for v in sc.values())
        else '<span class="err">CẦN XEM LẠI</span>'
    )
    ct = bao_cao.get("loi_cau_truc") or []
    ct_badge = '<span class="ok">ĐẠT (Khớp 100% khung)</span>' if not ct else f'<span class="err">{e("; ".join(ct))}</span>'
    vk_html = (
        f"<pre>{e(json.dumps(bao_cao['vong_kin'], ensure_ascii=False, indent=2))}</pre>"
        if "vong_kin" in bao_cao
        else "<p><i>Chưa bật --vong-kin</i></p>"
    )

    return f"""<!doctype html>
<html lang="vi">
<head>
<meta charset="utf-8"/>
<title>Dựng lại quảng cáo từ khung {e(ad_id)}</title>
<style>
  body {{ font-family: Arial, sans-serif; background: #f4f6f8; color: #1c1e21; margin: 24px; }}
  h1 {{ font-size: 20px; margin-bottom: 4px; }}
  .sub {{ color: #606770; margin-bottom: 20px; }}
  .grid {{ display: grid; grid-template-columns: 580px 1fr; gap: 24px; align-items: start; }}
  .card {{ background: #fff; border: 1px solid #dcdfe6; border-radius: 8px; padding: 16px; margin-bottom: 16px; }}
  .card h2 {{ font-size: 15px; margin-top: 0; border-bottom: 1px solid #eee; padding-bottom: 8px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  th, td {{ text-align: left; padding: 6px 8px; border-bottom: 1px solid #f0f0f0; vertical-align: top; }}
  th {{ width: 140px; color: #555; }}
  pre {{ background: #f7f8fa; padding: 10px; border-radius: 6px; white-space: pre-wrap; font-size: 12px; }}
  .ok {{ color: #137333; font-weight: bold; }}
  .err {{ color: #c5221f; font-weight: bold; }}
</style>
</head>
<body>
  <h1>Kết quả Dựng lại quảng cáo từ bộ khung: {e(ad_id)}</h1>
  <div class="sub">Sản phẩm mới: <b>{e(san_pham)}</b> · Chế độ: <b>{e(bao_cao.get('che_do', ''))}</b></div>
  <div class="grid">
    <div class="card">
      <h2>1. Mô phỏng giao diện &amp; bố cục (Wireframe SVG)</h2>
      {svg_str}
    </div>
    <div>
      <div class="card">
        <h2>2. Nội dung 5 ô chữ &amp; chữ đè ảnh mới</h2>
        <table>{rows_cr}</table>
      </div>
      <div class="card">
        <h2>3. Kiểm định tự động 3 tầng</h2>
        <p><b>Chống sao chép:</b> {sc_badge}</p>
        <p><b>Tuân thủ cấu trúc khung:</b> {ct_badge}</p>
        <p><b>Kiểm tra vòng kín (mổ xẻ ngược đối chiếu khung gốc):</b></p>
        {vk_html}
      </div>
      <div class="card">
        <h2>4. Prompt tạo ảnh mới (đưa vào công cụ sinh ảnh)</h2>
        <pre>{e(prompt_anh)}</pre>
      </div>
      <div class="card">
        <h2>5. Bộ khung cấu trúc đã rút gọn (đã xóa sạch chữ gốc)</h2>
        <pre>{e(json.dumps(khung, ensure_ascii=False, indent=2))}</pre>
      </div>
    </div>
  </div>
</body>
</html>"""


# ------------------------------------------------------------------ 4. Kiểm định 3 tầng
def _tu(t):
    return re.findall(r"\w+", (t or "").lower())


def _ng(ws, n=3):
    return {tuple(ws[i : i + n]) for i in range(len(ws) - n + 1)}


def kiem_tra_sao_chep(moi, goc, nguong=0.15, chuoi_dai=6):
    """So từng ô chữ mới với toàn bộ chữ gốc: tỉ lệ cụm 3 từ trùng và đoạn trùng liên tiếp dài nhất."""
    ref = _tu(" ".join(str(v) for v in goc if v))
    kq = {}
    for k, v in moi.items():
        if k == "cta" or not v:
            continue
        for i, t in enumerate(v if isinstance(v, list) else [v]):
            w = _tu(t)
            ng = _ng(w)
            ov = len(ng & _ng(ref)) / len(ng) if ng else 0.0
            sm = difflib.SequenceMatcher(None, w, ref, autojunk=False)
            dai = sm.find_longest_match(0, len(w), 0, len(ref)).size
            kq[k if not isinstance(v, list) else f"{k}[{i}]"] = {
                "ti_le_cum_3_tu_trung": round(ov, 2),
                "doan_trung_dai_nhat_tu": dai,
                "nghi_sao_chep": bool(ov > nguong or dai >= chuoi_dai),
            }
    return kq


def kiem_tra_cau_truc(khung, gen):
    loi = []
    tf = khung["lop3"]["o_chu"]
    for k in O_CHU:
        vt = tf[k]["vai_tro"]
        v = (gen or {}).get(k)
        co_o = (
            khung["lop2"]["chien_luoc_theo_o"][k] not in ("not_visible", "duplicate")
            and vt not in ("Không thấy", "Lặp lại ô khác")
        )
        if co_o and not v:
            loi.append(f"{k}: khung có ô này nhưng nội dung mới đang trống")
        if not co_o and v:
            loi.append(f"{k}: khung không có ô này (vai trò '{vt}') nhưng nội dung mới lại có chữ")
    pt = (gen or {}).get("primary_text")
    if pt:
        lo, hi = DO_DAI.get(tf["primary_text"]["do_dai"], (0, 10_000))
        if not (lo <= len(pt) <= hi):
            loi.append(
                f"primary_text dài {len(pt)} ký tự, ngoài khoảng {lo}-{hi} của nhóm '{tf['primary_text']['do_dai']}'"
            )
    if not (gen or {}).get("cta"):
        loi.append("thiếu chữ nút CTA")
    co_overlay = bool(khung["lop3"]["thanh_phan"].get("overlay_text"))
    co_txt_img = bool((gen or {}).get("text_in_image"))
    if co_overlay and not co_txt_img:
        loi.append("khung có chữ đè ảnh nhưng text_in_image trống")
    if not co_overlay and co_txt_img:
        loi.append("khung không có chữ đè ảnh nhưng text_in_image lại có nội dung")
    if not khung["lop4"]["co_offer"] and (gen or {}).get("noi_dung_offer", {}) and (gen["noi_dung_offer"].get("hua_gi")):
        loi.append("khung không có offer nhưng nội dung mới đã bịa thêm ưu đãi")
    return loi


def vong_kin(khung_goc_ad, gen, schema, che_do, provider=None, model=None):
    """Mổ xẻ ngược phần chữ mới và đối chiếu độ khớp với bộ khung gốc."""
    import chay_tron_vong as CTV

    bk_chuan = M.trich_bo_khung_chuan(khung_goc_ad)
    res = CTV.phan_tich_nguoc_4_lop(gen, bk_chuan, mode="api" if che_do == "api" else "rule")
    g = khung_goc_ad
    return {
        "phuong_phap": res.get("nguon_doi_chieu", "rule (offline)"),
        "diem_nhat_quan_4_lop": res.get("diem_nhat_quan_tong_the", 0.0),
        "L1_cam_xuc_Jaccard": round(res["lop1"]["jaccard"], 2),
        "L2_tong_the_Jaccard": round(res["lop2"]["jaccard"], 2),
        "L4_co_offer_khop": res["lop4"]["co_offer_khop"],
        "L4_diem_trung_binh": round(res["lop4"]["diem_trung_binh_lop4"], 2),
        "vai_tro_o_chu_khop": {
            k: bool(gen.get(k)) == (g["layer3"]["text_fields"][t]["role"] not in ("Không thấy", "Lặp lại ô khác"))
            for k, t in (("primary_text", "primary"), ("headline", "headline"), ("description", "description"))
        },
        "ket_luan": res.get("ket_luan", ""),
    }


def _goi_api_tu_sua(khung, goc_txt, provider, model, prompt, retries=2):
    """Gọi API sinh quảng cáo mới, tự động yêu cầu AI sửa nếu vi phạm cấu trúc hoặc sao chép."""
    history = []
    gen = None
    for lan in range(retries + 1):
        text = _goi_llm_json(provider, model, prompt, history=history, system=SYSTEM_DL)
        try:
            gen = MX.trich_json(text)
            for k in ("primary_text", "headline", "description"):
                if isinstance(gen.get(k), str):
                    gen[k] = _chuan_hoa_viet(gen[k])
            if isinstance(gen.get("text_in_image"), str):
                gen["text_in_image"] = [_chuan_hoa_viet(x) for x in re.split(r"\s*\|\s*|\n+", gen["text_in_image"]) if x.strip()]
            elif isinstance(gen.get("text_in_image"), list):
                gen["text_in_image"] = [_chuan_hoa_viet(str(x)) for x in gen["text_in_image"] if str(x).strip()]

            loi_ct = kiem_tra_cau_truc(khung, gen)
            sc = kiem_tra_sao_chep(
                {k: gen.get(k) for k in ("primary_text", "headline", "description", "text_in_image", "display_link")},
                goc_txt,
            )
            loi_sc = [f"ô '{k}' trùng cụm từ của mẫu gốc" for k, v in sc.items() if v["nghi_sao_chep"]]
            tat_ca_loi = loi_ct + loi_sc
        except Exception as ex:
            gen = None
            tat_ca_loi = [f"JSON trả về không đọc được: {ex}"]

        if not tat_ca_loi:
            return gen
        if lan < retries:
            print(f"    [Tự sửa vòng {lan + 1}] Phát hiện {len(tat_ca_loi)} điểm lệch khung, đang yêu cầu AI chỉnh lại...", flush=True)
            history += [
                {"role": "assistant", "content": text},
                {
                    "role": "user",
                    "content": "Nội dung vừa tạo chưa đạt các ràng buộc sau. Hãy chỉnh sửa và trả lại toàn bộ JSON:\n- "
                    + "\n- ".join(tat_ca_loi),
                },
            ]
    return gen


def _diem_chat_luong(bao_cao):
    """Chấm điểm nhanh phương án để chọn bản tốt nhất khi chạy --so-phuong-an > 1."""
    diem = 100.0
    diem -= 25.0 * len(bao_cao.get("loi_cau_truc") or [])
    sc = bao_cao.get("chong_sao_chep") or {}
    diem -= 30.0 * sum(1 for v in sc.values() if v.get("nghi_sao_chep"))
    vk = bao_cao.get("vong_kin") or {}
    if vk and "diem_nhat_quan_4_lop" in vk:
        diem += 30.0 * float(vk.get("diem_nhat_quan_4_lop", 0))
    return round(diem, 2)


# ------------------------------------------------------------------ 5. Điều phối chạy chính
def xu_ly_mot_khung(ad, a, schema, provider=None, model=None, custom_out_dir=None):
    khung = rut_gon_khung(ad)
    ngon_ngu = {"vi": "tiếng Việt", "en": "English", "km": "ភាសាខ្មែរ (Khmer)"}.get(
        a.ngon_ngu or ad["meta"]["language"], a.ngon_ngu or "tiếng Việt"
    )
    out = custom_out_dir or os.path.join("dung_lai", ad["id"])
    os.makedirs(out, exist_ok=True)

    prompt = tao_prompt_dung_lai(khung, a.san_pham, ngon_ngu, goc_bien_the=1)
    with open(os.path.join(out, "prompt_dung_lai.txt"), "w", encoding="utf-8") as f:
        f.write(SYSTEM_DL + "\n\n" + prompt)
    with open(os.path.join(out, "bo_khung.json"), "w", encoding="utf-8") as f:
        json.dump(khung, f, ensure_ascii=False, indent=2)

    print(f"\n=== Khung {ad['id']} ({ad['meta'].get('advertiser')}) -> {out}/ ===")
    goc_txt = _cac_chu_goc(ad)

    if a.mode == "khung":
        creative = {k: None for k in ("primary_text", "headline", "description", "cta", "display_link", "text_in_image")}
        svg = ve_khung_svg(khung, creative, f"Khung dựng lại từ {ad['id']} (chỉ giữ cấu trúc)")
        prompt_anh = tao_prompt_anh(khung, None, a.san_pham)
        with open(os.path.join(out, "khung_bo_cuc.svg"), "w", encoding="utf-8") as f:
            f.write(svg)
        with open(os.path.join(out, "prompt_anh.txt"), "w", encoding="utf-8") as f:
            f.write(prompt_anh)
        bao_cao = {"quang_cao_goc": ad["id"], "che_do": "khung"}
        with open(os.path.join(out, "bao_cao_kiem_tra.json"), "w", encoding="utf-8") as f:
            json.dump(bao_cao, f, ensure_ascii=False, indent=2)
        print("  Đã xuất bo_khung.json, khung_bo_cuc.svg, prompt_anh.txt.")
        return None

    if a.mode == "prompt":
        for pa in range(1, a.so_phuong_an + 1):
            p_pa = tao_prompt_dung_lai(khung, a.san_pham, ngon_ngu, goc_bien_the=pa)
            ten_p = "prompt_dung_lai.txt" if pa == 1 else f"prompt_dung_lai_pa{pa}.txt"
            with open(os.path.join(out, ten_p), "w", encoding="utf-8") as f:
                f.write(SYSTEM_DL + "\n\n" + p_pa)
        print(
            f"  Đã tạo {a.so_phuong_an} prompt trong {out}/. Dán vào chat AI, lưu JSON vào ket_qua_dung_lai/{ad['id']}.json rồi chạy --mode ingest."
        )
        return None

    so_pa = 1 if a.mode == "ingest" else max(1, a.so_phuong_an)
    cac_phuong_an = []

    for pa in range(1, so_pa + 1):
        if a.mode == "rule":
            gen = sinh_noi_dung_rule(khung, a.san_pham, bien_the=pa)
        elif a.mode == "ingest":
            p = a.ket_qua or os.path.join("ket_qua_dung_lai", ad["id"] + ".json")
            if not os.path.exists(p):
                sys.exit(f"Chưa có file {p}")
            with open(p, encoding="utf-8") as f:
                gen = MX.trich_json(f.read())
        else:
            print(f"  Đang gọi {provider} ({model}) sinh phương án {pa}/{so_pa}...", flush=True)
            p_pa = tao_prompt_dung_lai(khung, a.san_pham, ngon_ngu, goc_bien_the=pa)
            gen = _goi_api_tu_sua(khung, goc_txt, provider, model, p_pa)

        if not isinstance(gen, dict):
            sys.exit(f"Không sinh được JSON hợp lệ cho khung {ad['id']}.")

        creative = {k: gen.get(k) for k in ("primary_text", "headline", "description", "cta", "display_link", "text_in_image")}
        bao_cao = {"quang_cao_goc": ad["id"], "phuong_an": pa, "che_do": a.mode}
        bao_cao["chong_sao_chep"] = kiem_tra_sao_chep(
            {k: creative[k] for k in ("primary_text", "headline", "description", "text_in_image", "display_link")},
            goc_txt,
        )
        bao_cao["loi_cau_truc"] = kiem_tra_cau_truc(khung, gen)
        if a.vong_kin:
            bao_cao["vong_kin"] = vong_kin(
                ad,
                gen,
                schema,
                "api" if a.mode == "api" else "rule",
                provider if a.mode == "api" else None,
                model if a.mode == "api" else None,
            )
        bao_cao["diem_chat_luong"] = _diem_chat_luong(bao_cao)

        ban_ghi = {
            "id": f"{ad['id']}_MOI" + (f"_PA{pa}" if so_pa > 1 else ""),
            "nguon": ad["id"],
            "phuong_an": pa,
            "san_pham": a.san_pham,
            "creative": creative,
            "image_brief": gen.get("image_brief"),
            "noi_dung_offer": gen.get("noi_dung_offer"),
            "bang_chung": gen.get("bang_chung"),
            "kiem_dinh": bao_cao,
        }
        cac_phuong_an.append((ban_ghi, gen, bao_cao))

    cac_phuong_an.sort(key=lambda x: x[2]["diem_chat_luong"], reverse=True)
    ban_chinh, gen_chinh, bc_chinh = cac_phuong_an[0]
    creative_chinh = ban_chinh["creative"]

    svg = ve_khung_svg(khung, creative_chinh, f"Khung dựng lại từ {ad['id']} (chỉ giữ cấu trúc)")
    prompt_anh = tao_prompt_anh(khung, gen_chinh, a.san_pham)
    html_view = tao_html_xem_truoc(ad["id"], a.san_pham, khung, gen_chinh, bc_chinh, svg, prompt_anh)

    with open(os.path.join(out, "khung_bo_cuc.svg"), "w", encoding="utf-8") as f:
        f.write(svg)
    with open(os.path.join(out, "prompt_anh.txt"), "w", encoding="utf-8") as f:
        f.write(prompt_anh)
    with open(os.path.join(out, "xem_truoc.html"), "w", encoding="utf-8") as f:
        f.write(html_view)
    with open(os.path.join(out, "bao_cao_kiem_tra.json"), "w", encoding="utf-8") as f:
        json.dump(bc_chinh, f, ensure_ascii=False, indent=2)
    with open(os.path.join(out, "quang_cao_moi.json"), "w", encoding="utf-8") as f:
        json.dump(ban_chinh, f, ensure_ascii=False, indent=2)
    if so_pa > 1:
        with open(os.path.join(out, "tat_ca_phuong_an.json"), "w", encoding="utf-8") as f:
            json.dump([x[0] for x in cac_phuong_an], f, ensure_ascii=False, indent=2)

    print("  --- NỘI DUNG MỚI TỐT NHẤT ---")
    for k, v in creative_chinh.items():
        print(f"    {k}: {v}")
    sc_loi = [k for k, v in bc_chinh["chong_sao_chep"].items() if v["nghi_sao_chep"]]
    print(f"  Chống sao chép    : {'ĐẠT' if not sc_loi else 'CẦN XEM LẠI -> ' + str(sc_loi)}")
    print(f"  Kiểm tra cấu trúc : {'ĐẠT' if not bc_chinh['loi_cau_truc'] else bc_chinh['loi_cau_truc']}")
    if "vong_kin" in bc_chinh:
        print(f"  Kiểm tra vòng kín : {json.dumps(bc_chinh['vong_kin'], ensure_ascii=False)}")
    print(f"  Đã xuất: {out}/xem_truoc.html | khung_bo_cuc.svg | prompt_anh.txt | quang_cao_moi.json")
    return ban_chinh


def main():
    _nap_env()
    ap = argparse.ArgumentParser(description="Dựng lại quảng cáo mới từ bộ khung (chỉ giữ cấu trúc).")
    ap.add_argument("--khung", required=True, help="File JSON chứa bộ khung (kết quả mo_xe.py hoặc dữ liệu chuẩn)")
    ap.add_argument("--id", default=None, help="ID một quảng cáo làm khung (ví dụ QC01)")
    ap.add_argument("--ids", default=None, help="Danh sách nhiều ID cách nhau dấu phẩy (ví dụ QC01,QC04,QC06)")
    ap.add_argument("--tap", choices=["tune", "test", "all"], default=None, help="Chạy hàng loạt theo tập dữ liệu")
    ap.add_argument("--san-pham", required=True, help="Mô tả sản phẩm/thương hiệu MỚI (kèm ưu đãi nếu có)")
    ap.add_argument("--mode", choices=["khung", "rule", "prompt", "ingest", "api"], default="khung")
    ap.add_argument("--so-phuong-an", type=int, default=1, help="Số phương án sinh ra cho mỗi khung để chọn bản tốt nhất")
    ap.add_argument("--ngon-ngu", default=None, help="vi hoặc en... (mặc định theo quảng cáo gốc)")
    ap.add_argument("--ra-dir", default=None, help="Thư mục xuất kết quả khi chạy 1 khung")
    ap.add_argument("--bo-suu-tap", default="bo_suu_tap_quang_cao_moi.json", help="File JSON gom tất cả mẫu mới khi chạy nhiều khung")
    ap.add_argument("--ket-qua", default=None, help="(ingest) file JSON AI trả về")
    ap.add_argument("--schema", default="schema_quang_cao_v1.json")
    ap.add_argument("--vong-kin", action="store_true", help="Mổ xẻ ngược quảng cáo mới để đối chiếu vòng kín với khung gốc")
    ap.add_argument("--provider", choices=["auto", "gemini", "anthropic", "openai"], default="auto")
    ap.add_argument("--model", default=None)
    a = ap.parse_args()

    ids_chon = a.ids or a.id
    ds_khung = tai_danh_sach_khung(a.khung, ad_ids=ids_chon, tap=a.tap)
    with open(a.schema, encoding="utf-8") as f:
        schema = json.load(f)

    provider = model = None
    if a.mode == "api":
        provider = _chon_nha_cung_cap(a.provider)
        if not provider:
            sys.exit(
                "Chưa tìm thấy API key (GEMINI_API_KEY / ANTHROPIC_API_KEY / OPENAI_API_KEY). "
                "Bạn có thể dùng --mode rule (offline) hoặc --mode prompt (chat miễn phí)."
            )
        model = a.model or _model_mac_dinh(provider)

    tong_hop = []
    for ad in ds_khung:
        custom_dir = a.ra_dir if len(ds_khung) == 1 else None
        ban_ghi = xu_ly_mot_khung(ad, a, schema, provider=provider, model=model, custom_out_dir=custom_dir)
        if ban_ghi:
            tong_hop.append(ban_ghi)

    if len(tong_hop) > 1:
        with open(a.bo_suu_tap, "w", encoding="utf-8") as f:
            json.dump(tong_hop, f, ensure_ascii=False, indent=2)
        print(f"\nĐã tổng hợp {len(tong_hop)} quảng cáo mới vào {a.bo_suu_tap}")


if __name__ == "__main__":
    main()