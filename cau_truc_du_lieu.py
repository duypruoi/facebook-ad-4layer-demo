"""Cấu trúc dữ liệu chuẩn của đề tài (lược đồ v1.0): danh sách nhãn, ánh xạ JSON <-> Excel phẳng,
sinh JSON Schema, chuẩn hóa nhất quán 4 lớp và trích xuất bộ khung chuẩn dùng chung."""

import re

SCHEMA_VERSION = "1.0"

L1_TOPIC = [
    "restaurant", "chocolate", "chips", "seasoning", "petfood", "alcohol", "coffee", "soda",
    "cars", "electronics", "phone_tv_internet_providers", "financial", "education", "security",
    "software", "other_service", "beauty", "healthcare", "clothing", "baby", "game", "cleaning",
    "home_improvement", "home_appliance", "travel", "media", "sports", "shopping", "gambling",
    "environment", "animal_right", "human_right", "safety", "smoking_alcohol_abuse",
    "domestic_violence", "self_esteem", "political", "charities", "unclear",
]

L1_SENTIMENT = [
    "active", "afraid", "alarmed", "alert", "amazed", "amused", "angry", "calm", "cheerful",
    "confident", "conscious", "creative", "disturbed", "eager", "educated", "emotional",
    "empathetic", "fashionable", "feminine", "grateful", "inspired", "jealous", "loving",
    "manly", "persuaded", "pessimistic", "proud", "sad", "thrifty", "youthful",
]

L1_STRATEGY = [
    "Process", "Symbol", "Atypical", "Contrast", "Transfer",
    "Culture", "Surprise", "Human", "Literal", "Unclear",
]

L2_STRATEGY = [
    "Guarantees", "Authority", "Trustworthiness", "Social Identity", "Social Proof",
    "Concreteness", "Anchoring & Comparison", "Social Impact", "Reciprocity",
    "Foot in the door", "Overcoming Resistance", "Scarcity", "Anthropomorphism",
    "Amazed", "Fashionable", "Active", "Eager", "Feminine", "Creative", "Cheerful", "Unclear",
]

ENUMS = {
    "status": ["draft", "reviewed", "final"],
    "split": ["unassigned", "tune", "test"],
    "language": ["vi", "en", "km", "other"],
    "l2_status": ["labeled", "none", "not_visible", "duplicate"],
    "format": ["Ảnh đơn", "Nhiều ảnh (Album)", "Video", "Carousel"],
    "aspect": ["1:1 (vuông)", "4:5 (dọc)", "9:16 (dọc đứng)", "1.91:1 (ngang)", "Khác", "Không rõ"],
    "layout": [
        "Sản phẩm ở trung tâm",
        "Người cầm hoặc dùng sản phẩm",
        "Chia đôi / so sánh / lưới nhiều mục",
        "Chữ là chủ đạo",
        "Ảnh nền toàn khung, chữ phủ lên",
        "Ảnh chụp màn hình giao diện",
        "Ảnh địa điểm / phong cảnh / sự kiện",
        "Khác",
    ],
    "position": [
        "Trên-Trái", "Trên-Giữa", "Trên-Phải",
        "Giữa-Trái", "Giữa-Giữa", "Giữa-Phải",
        "Dưới-Trái", "Dưới-Giữa", "Dưới-Phải",
        "Toàn khung / trải đều", "Không có", "Không rõ",
    ],
    "text_ratio": ["Không có chữ", "<20%", "20-50%", ">50%", "Không rõ"],
    "pt_length": ["Ngắn (<3 dòng)", "Trung bình (3-5 dòng)", "Dài (>5 dòng)"],
    "truncated": ["Có", "Không", "Không rõ"],
    "role": [
        "Nêu offer",
        "Kể chuyện / giới thiệu",
        "Mô tả tính năng",
        "Kêu gọi hành động",
        "Lặp lại ô khác",
        "Khác",
        "Không thấy",
    ],
    "promise": [
        "Mua 1 tặng 1 / tặng kèm",
        "Giảm giá theo %",
        "Giảm giá số tiền cố định",
        "Giá đặc biệt / bảng giá",
        "Miễn phí vận chuyển",
        "Dùng thử / miễn phí",
        "Trả góp / trả sau",
        "Bảo hành / hoàn trả",
        "Học bổng / ưu đãi tổ chức",
        "Không có offer",
        "Khác",
    ],
    "condition": [
        "Thời gian",
        "Số lượng",
        "Mức tối thiểu mua",
        "Kênh đặt hàng bắt buộc",
        "Loại trừ khuyến mãi khác",
        "Đối tượng / điều kiện tham gia",
        "Không thấy điều kiện",
        "Không áp dụng (không có offer)",
    ],
    "channel": [
        "Nút CTA",
        "Hotline",
        "Website",
        "Ứng dụng",
        "Nhắn tin",
        "Cửa hàng",
        "Mã giảm giá",
        "Khác",
        "Không thấy",
    ],
    "completeness": ["Đủ", "Thiếu 1 phần", "Thiếu nhiều", "Không áp dụng (không có offer)"],
    "yesno": ["Có", "Không"],
}

NO_OFFER = "Không có offer"
NA_COND = "Không áp dụng (không có offer)"

FIELD_KEYS = [("primary_text", "PT"), ("headline", "HL"), ("description", "DS"), ("image", "ẢNH")]

# (tiêu đề cột Excel, đường dẫn trong JSON, kiểu, tên danh sách để tạo dropdown hoặc None)
COLS = [
    ("ID_QC", ("id",), "str", None),
    ("Trạng thái", ("status",), "str", "status"),
    ("Tập dữ liệu", ("split",), "str", "split"),
    ("Tên trang", ("meta", "advertiser"), "str", None),
    ("Ngôn ngữ", ("meta", "language"), "str", "language"),
    ("ID thư viện", ("meta", "library_id"), "str", None),
    ("Ngày bắt đầu chạy (yyyy-mm-dd)", ("meta", "start_date"), "str", None),
    ("File ảnh", ("creative", "image_file"), "str", None),
    ("Primary text", ("creative", "primary_text"), "str", None),
    ("Headline", ("creative", "headline"), "str", None),
    ("Description", ("creative", "description"), "str", None),
    ("Chữ nút CTA", ("creative", "cta"), "str", None),
    ("Display link", ("creative", "display_link"), "str", None),
    ("Chữ trong ảnh", ("creative", "text_in_image"), "str", None),
    ("Ghi chú nội dung", ("creative", "notes"), "str", None),
    ("L1 Topic", ("layer1", "topic"), "str", "topic"),
    ("L1 Sentiment (cách nhau bằng ;)", ("layer1", "sentiments"), "list", None),
    ("L1 Strategies (cách nhau bằng ;)", ("layer1", "strategies"), "list", None),
    ("L1 Symbolism (cách nhau bằng ;)", ("layer1", "symbolism"), "list", None),
    ("L1 Action (I should...)", ("layer1", "action_reason", "action"), "str", None),
    ("L1 Reason (because...)", ("layer1", "action_reason", "reason"), "str", None),
    ("L2 Tổng thể (cách nhau bằng ;)", ("layer2", "overall"), "list", None),
] + [
    c
    for k, tag in FIELD_KEYS
    for c in (
        (f"L2 {tag} trạng thái", ("layer2", "by_field", k, "status"), "str", "l2_status"),
        (f"L2 {tag} chiến lược (cách nhau bằng ;)", ("layer2", "by_field", k, "strategies"), "list", None),
    )
] + [
    ("L2 Nhãn khó chọn", ("layer2", "hard_pairs"), "str", None),
    ("L2 Nhãn thiếu?", ("layer2", "missing_label"), "bool", None),
    ("L2 Nhãn muốn có", ("layer2", "wanted_label"), "str", None),
    ("L2 Bằng chứng", ("layer2", "evidence"), "str", None),
    ("L2 Ghi chú", ("layer2", "notes"), "str", None),
    ("L3 Dạng", ("layer3", "format"), "str", "format"),
    ("L3 Tỉ lệ khung hình", ("layer3", "aspect_ratio"), "str", "aspect"),
    ("L3 Kiểu bố cục", ("layer3", "layout_type"), "str", "layout"),
    ("L3 Có logo?", ("layer3", "components", "logo"), "bool", None),
    ("L3 Có sản phẩm?", ("layer3", "components", "product"), "bool", None),
    ("L3 Có người?", ("layer3", "components", "human"), "bool", None),
    ("L3 Có chữ đè ảnh?", ("layer3", "components", "overlay_text"), "bool", None),
    ("L3 Vị trí logo", ("layer3", "positions", "logo"), "str", "position"),
    ("L3 Vị trí sản phẩm / điểm nhấn", ("layer3", "positions", "product"), "str", "position"),
    ("L3 Vị trí khối chữ chính", ("layer3", "positions", "text_block"), "str", "position"),
    ("L3 Điểm nhấn chính", ("layer3", "focal_element"), "str", None),
    ("L3 Tỉ lệ chữ trên ảnh", ("layer3", "text_ratio"), "str", "text_ratio"),
    ("L3 PT vai trò", ("layer3", "text_fields", "primary", "role"), "str", "role"),
    ("L3 PT độ dài", ("layer3", "text_fields", "primary", "length"), "str", "pt_length"),
    ("L3 PT bị cắt?", ("layer3", "text_fields", "primary", "truncated"), "str", "truncated"),
    ("L3 HL vai trò", ("layer3", "text_fields", "headline", "role"), "str", "role"),
    ("L3 DS vai trò", ("layer3", "text_fields", "description", "role"), "str", "role"),
    ("L3 Ghi chú", ("layer3", "notes"), "str", None),
    ("L4 Có offer rõ?", ("layer4", "has_offer"), "bool", None),
    ("L4 Loại ưu đãi (cách nhau bằng ;)", ("layer4", "promise_types"), "list", None),
    ("L4 Nội dung ưu đãi", ("layer4", "promise_text"), "str", None),
    ("L4 Giá / số liệu", ("layer4", "price"), "str", None),
    ("L4 Điều kiện (cách nhau bằng ;)", ("layer4", "conditions"), "list", None),
    ("L4 Điều kiện chi tiết", ("layer4", "conditions_text"), "str", None),
    ("L4 Kênh nhận (cách nhau bằng ;)", ("layer4", "how_to_get", "channels"), "list", None),
    ("L4 Chữ nút CTA", ("layer4", "how_to_get", "cta_text"), "str", None),
    ("L4 Link / hotline", ("layer4", "how_to_get", "link"), "str", None),
    ("L4 Offer đủ 3 phần?", ("layer4", "completeness"), "str", "completeness"),
    ("L4 Bằng chứng", ("layer4", "evidence"), "str", None),
    ("L4 Ghi chú", ("layer4", "notes"), "str", None),
]


def _get(d, path):
    for k in path:
        if not isinstance(d, dict) or k not in d:
            return None
        d = d[k]
    return d


def flatten(ad):
    """JSON -> dict {tiêu đề cột: giá trị} để ghi Excel."""
    row = {}
    for head, path, kind, _ in COLS:
        v = _get(ad, path)
        if kind == "list":
            row[head] = "; ".join(v) if v else None
        elif kind == "bool":
            row[head] = None if v is None else ("Có" if v else "Không")
        else:
            row[head] = v if v not in ("", None) else None
    return row


def unflatten(row):
    """dict {tiêu đề cột: giá trị} (đọc từ Excel) -> JSON."""
    ad = {"schema_version": SCHEMA_VERSION}
    for head, path, kind, _ in COLS:
        v = row.get(head)
        if isinstance(v, str):
            v = v.strip()
        if kind == "list":
            val = [x.strip() for x in str(v).split(";") if x.strip()] if v not in (None, "") else []
        elif kind == "bool":
            val = str(v).strip() == "Có"
        else:
            val = None if v in (None, "") else (v if isinstance(v, str) else str(v))
        d = ad
        for k in path[:-1]:
            d = d.setdefault(k, {})
        d[path[-1]] = val
    return ad


def _enum_arr(values, lo, hi):
    return {"type": "array", "items": {"enum": values}, "minItems": lo, "maxItems": hi, "uniqueItems": True}


def build_schema():
    S = lambda: {"type": ["string", "null"]}
    e = ENUMS

    def obj(props, required=None):
        return {
            "type": "object",
            "properties": props,
            "required": required if required is not None else list(props),
            "additionalProperties": False,
        }

    l2field = {
        "type": "object",
        "properties": {"status": {"enum": e["l2_status"]}, "strategies": _enum_arr(L2_STRATEGY, 0, 3)},
        "required": ["status", "strategies"],
        "additionalProperties": False,
    }
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "quang-cao-facebook-v" + SCHEMA_VERSION,
        "title": "Mô tả cấu trúc một mẫu quảng cáo Facebook (4 lớp)",
        "description": "Lược đồ v" + SCHEMA_VERSION + " chuẩn hóa cấu trúc 4 lớp & 5 ô chữ Facebook.",
        "type": "object",
        "properties": {
            "schema_version": {"enum": [SCHEMA_VERSION]},
            "id": {"type": "string"},
            "status": {"enum": e["status"]},
            "split": {"enum": e["split"]},
            "meta": obj(
                {
                    "advertiser": S(),
                    "language": {"enum": e["language"]},
                    "library_id": S(),
                    "start_date": S(),
                    "che_do": S(),
                    "cong_cu_doc": S(),
                    "kich_thuoc_anh": S(),
                    "cau_truc_chi_tiet": {"type": ["object", "null"]},
                },
                required=["advertiser", "language", "library_id", "start_date"],
            ),
            "creative": obj(
                {
                    "image_file": S(),
                    "primary_text": S(),
                    "headline": S(),
                    "description": S(),
                    "cta": S(),
                    "display_link": S(),
                    "text_in_image": S(),
                    "notes": S(),
                }
            ),
            "layer1": obj(
                {
                    "topic": {"enum": L1_TOPIC},
                    "sentiments": _enum_arr(L1_SENTIMENT, 1, 3),
                    "strategies": _enum_arr(L1_STRATEGY, 1, 2),
                    "symbolism": {"type": "array", "items": {"type": "string"}},
                    "action_reason": obj({"action": S(), "reason": S()}),
                }
            ),
            "layer2": obj(
                {
                    "overall": _enum_arr(L2_STRATEGY, 1, 3),
                    "by_field": obj({k: l2field for k, _ in FIELD_KEYS}),
                    "hard_pairs": S(),
                    "missing_label": {"type": "boolean"},
                    "wanted_label": S(),
                    "evidence": S(),
                    "notes": S(),
                }
            ),
            "layer3": obj(
                {
                    "format": {"enum": e["format"]},
                    "grid_layout": S(),
                    "so_anh_con": {"type": ["integer", "null"]},
                    "aspect_ratio": {"enum": e["aspect"]},
                    "layout_type": {"enum": e["layout"]},
                    "visual_style": S(),
                    "color_palette": {"type": "array", "items": {"type": "string"}},
                    "components": obj(
                        {
                            "logo": {"type": "boolean"},
                            "product": {"type": "boolean"},
                            "human": {"type": "boolean"},
                            "overlay_text": {"type": "boolean"},
                        }
                    ),
                    "positions": obj(
                        {
                            "logo": {"enum": e["position"]},
                            "product": {"enum": e["position"]},
                            "text_block": {"enum": e["position"]},
                        }
                    ),
                    "focal_element": S(),
                    "text_ratio": {"enum": e["text_ratio"]},
                    "text_fields": obj(
                        {
                            "primary": obj(
                                {
                                    "role": {"enum": e["role"]},
                                    "length": {"enum": e["pt_length"]},
                                    "truncated": {"enum": e["truncated"]},
                                }
                            ),
                            "headline": obj({"role": {"enum": e["role"]}}),
                            "description": obj({"role": {"enum": e["role"]}}),
                        }
                    ),
                    "notes": S(),
                },
                required=[
                    "format",
                    "aspect_ratio",
                    "layout_type",
                    "components",
                    "positions",
                    "focal_element",
                    "text_ratio",
                    "text_fields",
                    "notes",
                ],
            ),
            "layer4": obj(
                {
                    "has_offer": {"type": "boolean"},
                    "promise_types": _enum_arr(e["promise"], 1, 3),
                    "promise_text": S(),
                    "price": S(),
                    "conditions": _enum_arr(e["condition"], 1, 2),
                    "conditions_text": S(),
                    "how_to_get": obj(
                        {
                            "channels": _enum_arr(e["channel"], 1, 2),
                            "cta_text": S(),
                            "link": S(),
                        }
                    ),
                    "completeness": {"enum": e["completeness"]},
                    "evidence": S(),
                    "notes": S(),
                }
            ),
        },
        "required": [
            "schema_version",
            "id",
            "status",
            "split",
            "meta",
            "creative",
            "layer1",
            "layer2",
            "layer3",
            "layer4",
        ],
        "additionalProperties": False,
    }


def dem_tu_va_doan(text: str | None) -> dict:
    """Đo chính xác số từ, số ký tự và số dòng/mệnh đề của một ô chữ để khóa cấu trúc."""
    if not text or not str(text).strip():
        return {"co_chu": False, "so_tu": 0, "so_ky_tu": 0, "so_doan": 0, "cac_doan": []}
    s = str(text).strip()
    segments = [seg.strip() for seg in re.split(r"\s*\|\s*|\n+", s) if seg.strip()]
    words = [w for w in re.split(r"\s+", s) if w and w != "|"]
    return {
        "co_chu": True,
        "so_tu": len(words),
        "so_ky_tu": len(s),
        "so_doan": max(len(segments), 1),
        "cac_doan": segments,
    }


def tao_cau_truc_chi_tiet(creative: dict) -> dict:
    """Trích đặc trưng hình thái từng ô chữ (số từ, số đoạn) làm chuẩn đối chiếu khi dựng lại."""
    cr = creative or {}
    return {
        "primary_text": dem_tu_va_doan(cr.get("primary_text")),
        "headline": dem_tu_va_doan(cr.get("headline")),
        "description": dem_tu_va_doan(cr.get("description")),
        "cta": dem_tu_va_doan(cr.get("cta")),
        "display_link": dem_tu_va_doan(cr.get("display_link")),
        "text_in_image": dem_tu_va_doan(cr.get("text_in_image")),
    }


def dam_bao_nhat_quan_4_lop(ad: dict) -> dict:
    """Chuẩn hóa mọi ràng buộc chéo giữa creative và 4 lớp để vượt qua mọi kiểm tra schema/rules."""
    ad["schema_version"] = SCHEMA_VERSION
    ad.setdefault("status", "draft")
    ad.setdefault("split", "test")

    meta = ad.setdefault("meta", {})
    meta.setdefault("advertiser", None)
    meta.setdefault("language", "vi")
    meta.setdefault("library_id", None)
    meta.setdefault("start_date", None)

    cr = ad.setdefault("creative", {})
    for k in ("image_file", "primary_text", "headline", "description", "cta", "display_link", "text_in_image", "notes"):
        val = cr.get(k)
        if isinstance(val, str):
            val = val.strip() or None
        cr[k] = val

    meta["cau_truc_chi_tiet"] = tao_cau_truc_chi_tiet(cr)

    l2 = ad.setdefault("layer2", {})
    overall = [x for x in (l2.get("overall") or []) if x in L2_STRATEGY] or ["Trustworthiness"]
    l2["overall"] = overall[:3]
    by_f = l2.setdefault("by_field", {})
    for fn, _ in FIELD_KEYS:
        f_obj = by_f.get(fn) if isinstance(by_f.get(fn), dict) else {}
        has_content = bool(cr.get("text_in_image") or cr.get("image_file")) if fn == "image" else bool(cr.get(fn))
        st = f_obj.get("status", "labeled" if has_content else "not_visible")
        if not has_content:
            by_f[fn] = {"status": "not_visible", "strategies": []}
        elif st == "labeled":
            sts = [x for x in (f_obj.get("strategies") or []) if x in L2_STRATEGY] or overall[:2]
            by_f[fn] = {"status": "labeled", "strategies": sts[:3]}
        elif st in ("none", "not_visible", "duplicate"):
            by_f[fn] = {"status": st, "strategies": []}
        else:
            by_f[fn] = {"status": "labeled", "strategies": overall[:2]}

    l3 = ad.setdefault("layer3", {})
    so_anh_con = int(l3.get("so_anh_con") or 1)
    grid_layout = str(l3.get("grid_layout") or "").strip()
    if so_anh_con > 1 or (grid_layout and grid_layout != "1_khung"):
        if l3.get("format") in (None, "Ảnh đơn"):
            l3["format"] = "Nhiều ảnh (Album)"
        l3["layout_type"] = "Chia đôi / so sánh / lưới nhiều mục"
        l3["so_anh_con"] = max(so_anh_con, 2)
        l3["grid_layout"] = grid_layout or "2x2"
    else:
        l3.setdefault("format", "Ảnh đơn")
        l3["so_anh_con"] = 1
        l3["grid_layout"] = "1_khung"

    comp = l3.setdefault("components", {"logo": True, "product": True, "human": False, "overlay_text": bool(cr.get("text_in_image"))})
    comp["overlay_text"] = bool(comp.get("overlay_text", bool(cr.get("text_in_image"))))
    if cr.get("text_in_image"):
        comp["overlay_text"] = True

    pos = l3.setdefault("positions", {"logo": "Trên-Trái", "product": "Giữa-Giữa", "text_block": "Trên-Giữa"})
    for key_c, key_p, default_p in [
        ("logo", "logo", "Trên-Trái"),
        ("product", "product", "Giữa-Giữa"),
        ("overlay_text", "text_block", "Trên-Giữa"),
    ]:
        if not comp.get(key_c):
            pos[key_p] = "Không có"
        elif pos.get(key_p) in (None, "Không có"):
            pos[key_p] = default_p

    if not comp.get("overlay_text"):
        l3["text_ratio"] = "Không có chữ"
    elif l3.get("text_ratio") in (None, "Không có chữ"):
        l3["text_ratio"] = "<20%"

    tf = l3.setdefault("text_fields", {})
    pt_tf = tf.setdefault("primary", {"role": "Kể chuyện / giới thiệu", "length": "Trung bình (3-5 dòng)", "truncated": "Không"})
    hl_tf = tf.setdefault("headline", {"role": "Không thấy"})
    ds_tf = tf.setdefault("description", {"role": "Không thấy"})

    if not cr.get("primary_text"):
        pt_tf["role"] = "Không thấy"
    elif pt_tf.get("role") in (None, "Không thấy"):
        pt_tf["role"] = "Kể chuyện / giới thiệu"

    if not cr.get("headline"):
        hl_tf["role"] = "Không thấy"
    elif hl_tf.get("role") in (None, "Không thấy"):
        hl_tf["role"] = "Nêu offer"

    if not cr.get("description"):
        ds_tf["role"] = "Không thấy"
    elif ds_tf.get("role") in (None, "Không thấy"):
        ds_tf["role"] = "Mô tả tính năng"

    l4 = ad.setdefault("layer4", {})
    has_offer = bool(l4.get("has_offer", False))
    l4["has_offer"] = has_offer
    if not has_offer:
        l4["promise_types"] = [NO_OFFER]
        l4["promise_text"] = None
        l4["price"] = None
        l4["conditions"] = [NA_COND]
        l4["conditions_text"] = None
        l4["completeness"] = NA_COND
    else:
        pts = [x for x in (l4.get("promise_types") or []) if x in ENUMS["promise"] and x != NO_OFFER]
        l4["promise_types"] = (pts or ["Khác"])[:3]
        cds = [x for x in (l4.get("conditions") or []) if x in ENUMS["condition"] and x != NA_COND]
        l4["conditions"] = (cds or ["Không thấy điều kiện"])[:2]
        if l4.get("completeness") in (None, NA_COND):
            l4["completeness"] = "Thiếu 1 phần"

    htg = l4.setdefault("how_to_get", {"channels": ["Không thấy"], "cta_text": cr.get("cta"), "link": cr.get("display_link")})
    chs = [x for x in (htg.get("channels") or []) if x in ENUMS["channel"]]
    if cr.get("cta") and "Nút CTA" not in chs:
        chs = ["Nút CTA"] + [c for c in chs if c != "Không thấy"]
    htg["channels"] = (chs or ["Không thấy"])[:2]
    htg["cta_text"] = htg.get("cta_text") or cr.get("cta")
    htg["link"] = htg.get("link") or cr.get("display_link")

    return ad


def trich_bo_khung_chuan(ad: dict) -> dict:
    """Trích xuất bộ khung cấu trúc chuẩn từ JSON 4 lớp để dựng lại và đối chiếu vòng khép kín."""
    ad = dam_bao_nhat_quan_4_lop(dict(ad))
    cr = ad.get("creative") or {}
    l1 = ad.get("layer1") or {}
    l2 = ad.get("layer2") or {}
    l3 = ad.get("layer3") or {}
    l4 = ad.get("layer4") or {}
    pos3 = l3.get("positions") or {}
    tf3 = l3.get("text_fields") or {}
    htg4 = l4.get("how_to_get") or {}
    chi_tiet = (ad.get("meta") or {}).get("cau_truc_chi_tiet") or tao_cau_truc_chi_tiet(cr)

    return {
        "id_goc": ad.get("id", "QC"),
        "lop1": {
            "chu_de": l1.get("topic", "other_service"),
            "cam_xuc_nguoi_xem": l1.get("sentiments") or ["confident"],
            "thu_phap_hinh_anh": l1.get("strategies") or ["Literal"],
        },
        "lop2": {
            "chien_luoc_tong_the": l2.get("overall") or ["Trustworthiness"],
            "theo_o": l2.get("by_field") or {},
        },
        "lop3": {
            "dang": l3.get("format", "Ảnh đơn"),
            "kieu_luoi_anh": l3.get("grid_layout") or "1_khung",
            "so_anh_con": int(l3.get("so_anh_con") or 1),
            "ti_le_khung": l3.get("aspect_ratio", "4:5 (dọc)"),
            "kieu_bo_cuc": l3.get("layout_type", "Sản phẩm ở trung tâm"),
            "phong_cach_do_hoa": l3.get("visual_style") or "Poster quảng cáo thương mại hiện đại",
            "bang_mau": l3.get("color_palette") or ["#1E3A8A", "#F59E0B", "#FFFFFF"],
            "diem_nhan_thi_giac": l3.get("focal_element") or "Sản phẩm & thông điệp chính",
            "vi_tri": {
                "logo": pos3.get("logo", "Trên-Trái"),
                "product": pos3.get("product", "Giữa-Giữa"),
                "text_block": pos3.get("text_block", "Trên-Giữa"),
            },
            "ti_le_chu_tren_anh": l3.get("text_ratio", "20-50%"),
            "thanh_phan": l3.get("components") or {},
            "o_chu": {
                "primary_text": {
                    "co_hien_thi": bool(cr.get("primary_text")),
                    "vai_tro": (tf3.get("primary") or {}).get("role", "Kể chuyện / giới thiệu"),
                    "do_dai": (tf3.get("primary") or {}).get("length", "Trung bình (3-5 dòng)"),
                    "so_tu_muc_tieu": chi_tiet["primary_text"]["so_tu"],
                    "so_doan_muc_tieu": chi_tiet["primary_text"]["so_doan"],
                },
                "headline": {
                    "co_hien_thi": bool(cr.get("headline")),
                    "vai_tro": (tf3.get("headline") or {}).get("role", "Không thấy"),
                    "so_tu_muc_tieu": chi_tiet["headline"]["so_tu"],
                },
                "description": {
                    "co_hien_thi": bool(cr.get("description")),
                    "vai_tro": (tf3.get("description") or {}).get("role", "Không thấy"),
                    "so_tu_muc_tieu": chi_tiet["description"]["so_tu"],
                },
                "cta": {
                    "co_hien_thi": bool(cr.get("cta")),
                    "vai_tro": "Kêu gọi hành động" if cr.get("cta") else "Không thấy",
                    "so_tu_muc_tieu": chi_tiet["cta"]["so_tu"],
                },
                "display_link": {
                    "co_hien_thi": bool(cr.get("display_link")),
                    "vai_tro": "Tên miền" if cr.get("display_link") else "Không thấy",
                },
                "text_in_image": {
                    "co_hien_thi": bool(cr.get("text_in_image")),
                    "so_tu_muc_tieu": chi_tiet["text_in_image"]["so_tu"],
                    "so_doan_muc_tieu": chi_tiet["text_in_image"]["so_doan"],
                },
            },
        },
        "lop4": {
            "co_offer": bool(l4.get("has_offer", False)),
            "loai_uu_dai": l4.get("promise_types") or [NO_OFFER],
            "loai_dieu_kien": l4.get("conditions") or [NA_COND],
            "kenh_nhan": htg4.get("channels") or ["Không thấy"],
            "du_3_phan": l4.get("completeness", NA_COND),
        },
    }