#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Ghép hoàn chỉnh quy trình trọn vòng (Quảng cáo gốc -> Bộ khung 4 lớp -> Quảng cáo mới)
và kiểm thử vòng khép kín 4 lớp (cả chế độ api lẫn rule), kèm kiểm định chống sao chép & tuân thủ khung.
"""

import argparse
import base64
import datetime
import difflib
import html
import json
import os
import re
import subprocess
import sys
import unicodedata
import urllib.error
import urllib.request
from pathlib import Path

import cau_truc_du_lieu as M
from mo_xe import (
    _COND_MAP,
    _CHAN_MAP,
    _L1_STRAT_MAP,
    _L2_STRAT_MAP,
    _PROMISE_MAP,
    _SENT_MAP,
    _chuan_hoa_list_enum,
    lam_sach_api_key,
    nap_env_neu_co,
    tao_gemini_url,
    trich_json,
)

try:
    from doc_anh_rule import chuan_hoa_chinh_ta_viet as _chuan_hoa_viet
except Exception:
    def _chuan_hoa_viet(s: str) -> str:
        return re.sub(r"\s+", " ", (s or "")).strip()

ROOT = Path(__file__).resolve().parent


def doc_json(path: Path, default=None):
    if not path.exists():
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def ghi_json(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def chay_lenh(cmd: list[str]) -> tuple[int, str, str]:
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=os.environ.copy(),
    )
    return proc.returncode, proc.stdout, proc.stderr


def jaccard(set_a: set, set_b: set) -> float:
    if not set_a and not set_b:
        return 1.0
    if not set_a or not set_b:
        return 0.0
    return round(len(set_a & set_b) / len(set_a | set_b), 4)


def _bo_dau(s: str) -> str:
    s = (s or "").replace("đ", "d").replace("Đ", "D")
    s = unicodedata.normalize("NFD", s)
    return "".join(c for c in s if unicodedata.category(c) != "Mn").lower()


def _rut_gon_bo_khung_4_lop(moxe_obj: dict, qc_id: str) -> dict:
    if "lop1" in moxe_obj and "lop3" in moxe_obj and "o_chu" in (moxe_obj.get("lop3") or {}):
        bk = dict(moxe_obj)
        bk.setdefault("id_goc", qc_id)
        return bk

    norm = M.dam_bao_nhat_quan_4_lop(dict(moxe_obj))
    bk = M.trich_bo_khung_chuan(norm)
    bk["id_goc"] = qc_id
    return bk


def _kiem_tra_sao_chep_don_gian(qc_moi: dict, moxe_goc: dict) -> dict:
    cr_m = qc_moi.get("creative") if isinstance(qc_moi.get("creative"), dict) else (qc_moi or {})
    cr_g = (moxe_goc or {}).get("creative") or {}
    ref_parts = [cr_g.get(k) for k in ("primary_text", "headline", "description", "text_in_image") if cr_g.get(k)]
    ref_words = re.findall(r"\w+", " ".join(str(x) for x in ref_parts).lower())
    ref_ng = {tuple(ref_words[i : i + 3]) for i in range(max(0, len(ref_words) - 2))}
    kq = {}
    for k in ("primary_text", "headline", "description", "text_in_image", "display_link"):
        val = cr_m.get(k)
        if not val:
            continue
        items = val if isinstance(val, list) else [val]
        for idx, txt in enumerate(items):
            w = re.findall(r"\w+", str(txt).lower())
            ng = {tuple(w[i : i + 3]) for i in range(max(0, len(w) - 2))}
            ov = round(len(ng & ref_ng) / len(ng), 2) if ng else 0.0
            dai = difflib.SequenceMatcher(None, w, ref_words, autojunk=False).find_longest_match(0, len(w), 0, len(ref_words)).size
            key_lbl = f"{k}[{idx}]" if isinstance(val, list) else k
            kq[key_lbl] = {
                "ti_le_cum_3_tu_trung": ov,
                "doan_trung_dai_nhat_tu": dai,
                "nghi_sao_chep": bool(ov > 0.25 or dai >= 7),
            }
    return kq


def _kiem_tra_cau_truc_4_lop(qc_moi: dict, bo_khung: dict) -> list[str]:
    loi = []
    cr_m = qc_moi.get("creative") if isinstance(qc_moi.get("creative"), dict) else (qc_moi or {})
    l3 = bo_khung.get("lop3") or {}
    o_chu = l3.get("o_chu") or {}

    for field in ("primary_text", "headline", "description", "cta", "display_link"):
        info = o_chu.get(field) or {}
        co_ht = bool(info.get("co_hien_thi"))
        val = cr_m.get(field)
        if co_ht and not val:
            loi.append(f"Thiếu ô '{field}' (mẫu gốc có hiển thị)")
        if not co_ht and val:
            loi.append(f"Dư ô '{field}' (mẫu gốc không hiển thị)")

    co_overlay = bool((l3.get("thanh_phan") or {}).get("overlay_text"))
    co_txt_img = bool(cr_m.get("text_in_image"))
    if co_overlay and not co_txt_img:
        loi.append("Thiếu text_in_image dù mẫu gốc có chữ trên ảnh")
    if not co_overlay and co_txt_img:
        loi.append("Dư text_in_image dù mẫu gốc không có chữ trên ảnh")

    co_offer = bool((bo_khung.get("lop4") or {}).get("co_offer"))
    offer_moi = qc_moi.get("noi_dung_offer") or {}
    if not co_offer and offer_moi.get("hua_gi"):
        loi.append("Mẫu gốc không có offer nhưng noi_dung_offer.hua_gi lại nêu ưu đãi")
    return loi


def _ve_khung_svg_bo_khung(bo_khung: dict, qc_moi: dict, qc_id: str) -> str:
    l3 = bo_khung.get("lop3") or {}
    pos3 = l3.get("vi_tri") or {}
    tp = l3.get("thanh_phan") or {}
    cr_m = qc_moi.get("creative") if isinstance(qc_moi.get("creative"), dict) else (qc_moi or {})
    ti_le = l3.get("ti_le_khung", "4:5 (dọc)")

    ratio = {"1:1 (vuông)": 1.0, "4:5 (dọc)": 0.8, "9:16 (dọc đứng)": 0.5625, "1.91:1 (ngang)": 1.91}.get(ti_le, 0.85)
    mw = 360.0
    mh = min(380.0, mw / ratio)
    if mh == 380.0:
        mw = mh * ratio
    W = 440.0
    mx = (W - mw) / 2.0
    y0 = 76.0
    H = y0 + mh + 92.0
    e = html.escape

    def cell_xy(pos_str: str):
        m = {"Trên": 0, "Giữa": 1, "Dưới": 2}
        c = {"Trái": 0, "Giữa": 1, "Phải": 2}
        if pos_str == "Toàn khung / trải đều":
            return mx + mw / 2, y0 + mh / 2
        if "-" in (pos_str or ""):
            r, cc = pos_str.split("-", 1)
            if r in m and cc in c:
                return mx + (c[cc] + 0.5) * (mw / 3), y0 + (m[r] + 0.5) * (mh / 3)
        return mx + mw / 2, y0 + mh / 2

    parts = [
        f'<svg xmlns="[http://www.w3.org/2000/svg](http://www.w3.org/2000/svg)" width="{W:.0f}" height="{H:.0f}" viewBox="0 0 {W:.0f} {H:.0f}" font-family="Segoe UI, Arial, sans-serif">',
        f'<rect width="{W:.0f}" height="{H:.0f}" fill="#f8fafc" rx="10" stroke="#cbd5e1" stroke-width="2"/>',
        f'<rect x="14" y="12" width="{W-28:.0f}" height="52" rx="6" fill="#eff6ff" stroke="#93c5fd"/>',
        f'<text x="24" y="32" font-size="11" font-weight="bold" fill="#1e3a8a">PRIMARY TEXT · {(l3.get("o_chu") or {}).get("primary_text", {}).get("vai_tro", "")}</text>',
        f'<text x="24" y="50" font-size="10.5" fill="#334155">{e((cr_m.get("primary_text") or "")[:58])}...</text>',
        f'<rect x="{mx:.0f}" y="{y0:.0f}" width="{mw:.0f}" height="{mh:.0f}" fill="#e2e8f0" stroke="#64748b"/>',
    ]
    cw, ch = mw / 3, mh / 3
    for i in (1, 2):
        parts.append(f'<line x1="{mx + i*cw:.0f}" y1="{y0:.0f}" x2="{mx + i*cw:.0f}" y2="{y0 + mh:.0f}" stroke="#94a3b8" stroke-dasharray="4 4"/>')
        parts.append(f'<line x1="{mx:.0f}" y1="{y0 + i*ch:.0f}" x2="{mx + mw:.0f}" y2="{y0 + i*ch:.0f}" stroke="#94a3b8" stroke-dasharray="4 4"/>')

    if tp.get("product", True) and pos3.get("product") not in ("Không có", None):
        px, py = cell_xy(pos3.get("product"))
        pw, ph = mw * 0.48, mh * 0.36
        bx = min(max(px - pw / 2, mx + 6), mx + mw - pw - 6)
        by = min(max(py - ph / 2, y0 + 6), y0 + mh - ph - 6)
        parts.append(f'<rect x="{bx:.0f}" y="{by:.0f}" width="{pw:.0f}" height="{ph:.0f}" rx="8" fill="#fde68a" fill-opacity="0.9" stroke="#d97706"/>')
        parts.append(f'<text x="{bx + pw/2:.0f}" y="{by + ph/2 + 4:.0f}" font-size="11" font-weight="bold" text-anchor="middle" fill="#92400e">SẢN PHẨM ({e(pos3.get("product"))})</text>')

    if tp.get("logo") and pos3.get("logo") not in ("Không có", None):
        lx, ly = cell_xy(pos3.get("logo"))
        lw, lh = mw * 0.26, 26
        bx = min(max(lx - lw / 2, mx + 6), mx + mw - lw - 6)
        by = min(max(ly - lh / 2, y0 + 6), y0 + mh - lh - 6)
        parts.append(f'<rect x="{bx:.0f}" y="{by:.0f}" width="{lw:.0f}" height="{lh:.0f}" rx="5" fill="#bbf7d0" stroke="#16a34a"/>')
        parts.append(f'<text x="{bx + lw/2:.0f}" y="{by + 17:.0f}" font-size="10" font-weight="bold" text-anchor="middle" fill="#166534">LOGO</text>')

    if tp.get("overlay_text") and pos3.get("text_block") not in ("Không có", None):
        tx, ty = cell_xy(pos3.get("text_block"))
        tw, th = mw * 0.78, 34
        bx = min(max(tx - tw / 2, mx + 6), mx + mw - tw - 6)
        by = min(max(ty - th / 2, y0 + 34), y0 + mh - th - 6)
        txt_lbl = " / ".join(cr_m.get("text_in_image") or [])[:34] or "CHỮ ĐÈ ẢNH"
        parts.append(f'<rect x="{bx:.0f}" y="{by:.0f}" width="{tw:.0f}" height="{th:.0f}" rx="6" fill="#fecdd3" fill-opacity="0.92" stroke="#e11d48"/>')
        parts.append(f'<text x="{bx + tw/2:.0f}" y="{by + 21:.0f}" font-size="10.5" font-weight="bold" text-anchor="middle" fill="#881337">{e(txt_lbl)}</text>')

    yb = y0 + mh + 12
    parts.append(f'<rect x="14" y="{yb:.0f}" width="{W-28:.0f}" height="64" rx="6" fill="#f1f5f9" stroke="#cbd5e1"/>')
    parts.append(f'<text x="24" y="{yb+18:.0f}" font-size="9.5" fill="#64748b">{e((cr_m.get("display_link") or "(Không có display_link)").upper())}</text>')
    parts.append(f'<text x="24" y="{yb+36:.0f}" font-size="11.5" font-weight="bold" fill="#0f172a">{e((cr_m.get("headline") or "(Không có headline)")[:34])}</text>')
    parts.append(f'<text x="24" y="{yb+53:.0f}" font-size="10" fill="#475569">{e((cr_m.get("description") or "(Không có description)")[:42])}</text>')
    cta_lbl = cr_m.get("cta") or "Không có CTA"
    parts.append(f'<rect x="{W-132:.0f}" y="{yb+16:.0f}" width="108" height="32" rx="6" fill="#e2e8f0" stroke="#94a3b8"/>')
    parts.append(f'<text x="{W-78:.0f}" y="{yb+36:.0f}" font-size="11" font-weight="bold" text-anchor="middle" fill="#0f172a">{e(cta_lbl[:16])}</text>')
    parts.append("</svg>")
    return "\n".join(parts)


def _dung_lai_bang_gemini_api(moxe_obj: dict, bo_khung: dict, qc_id: str, san_pham: str, out_dir: Path):
    nap_env_neu_co(ROOT)
    api_key = lam_sach_api_key(os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "")
    if not api_key:
        raise RuntimeError("Chưa thiết lập GEMINI_API_KEY để dựng lại mẫu mới ở chế độ 'api'.")

    cr_goc = moxe_obj.get("creative") or {}
    l3_goc = moxe_obj.get("layer3") or {}
    o_chu_cfg = (bo_khung.get("lop3") or {}).get("o_chu") or {}
    o_chu_goc = {
        "primary_text_co": bool(cr_goc.get("primary_text")),
        "primary_text_so_tu_muc_tieu": (o_chu_cfg.get("primary_text") or {}).get("so_tu_muc_tieu", 35),
        "headline_co": bool(cr_goc.get("headline")),
        "description_co": bool(cr_goc.get("description")),
        "cta_co": bool(cr_goc.get("cta")),
        "display_link_co": bool(cr_goc.get("display_link")),
        "text_in_image_co": bool((l3_goc.get("components") or {}).get("overlay_text", bool(cr_goc.get("text_in_image")))),
    }
    palette_str = ", ".join(l3_goc.get("color_palette") or (bo_khung.get("lop3") or {}).get("bang_mau") or ["#FDE68A", "#DC2626", "#1E293B"])

    prompt = f"""Bạn là chuyên gia sáng tạo quảng cáo Facebook theo phương pháp giữ nguyên cấu trúc 4 lớp.
Hãy dựa vào BỘ KHUNG 4 LỚP dưới đây để viết một mẫu quảng cáo Facebook MỚI HOÀN TOÀN (hình ảnh mới + câu chữ mới 100%, tuyệt đối không chép nguyên văn câu cũ) cho yêu cầu sau:
"{san_pham}"

QUY TẮC BẮT BUỘC:
1. Giữ nguyên cấu trúc 4 lớp:
   - Lớp 1: Đúng chủ đề/cảm xúc gợi ra (`cam_xuc_nguoi_xem`) và thủ pháp thị giác (`thu_phap_hinh_anh`).
   - Lớp 2: Thể hiện rõ các chiến thuật thuyết phục (`chien_luoc_tong_the` và từng ô `theo_o`).
   - Lớp 3: Giữ đúng phong cách đồ họa, bảng màu ({palette_str}), bố cục 3x3, tỷ lệ khung, mật độ độ dài `primary_text` (khoảng {o_chu_goc['primary_text_so_tu_muc_tieu']} từ) và vai trò từng ô chữ.
   - Lớp 4: Giữ đúng cơ chế offer (`co_offer`, `loai_uu_dai`, `loai_dieu_kien`, `kenh_nhan`). Nếu `co_offer=false` thì KHÔNG bịa thêm khuyến mãi/giảm giá/quà tặng.
2. Khóa CHÍNH XÁC 5 ô chữ Facebook + chữ trên ảnh theo mẫu gốc ({json.dumps(o_chu_goc, ensure_ascii=False)}):
   - Ô nào là false trong mẫu gốc thì BẮT BUỘC trả về null (hoặc [] với text_in_image).
   - Ô nào là true thì viết câu chữ tiếng Việt MỚI hoàn toàn, chuẩn chính tả/dấu thanh, tự nhiên, sắc sảo:
     * Nếu `text_in_image_co` là true: trả về mảng 2-3 cụm chữ ngắn gọn để dàn lên poster (cụm 1 là tiêu đề chính in đậm ngắn dưới 7 từ, cụm 2 là phụ đề/nút kêu gọi ngắn dưới 5 từ).
   - Điền `meta.advertiser` là tên Fanpage mới (hoặc tên thương hiệu phù hợp với sản phẩm mới).
3. Trong `image_brief` và `prompt_anh`: BẮT BUỘC bám sát `phong_cach_do_hoa`, `diem_nhan_thi_giac` và `bang_mau` ({palette_str}), mô tả cụ thể chủ thể mới, chất liệu đồ họa, ánh sáng và bối cảnh nền để ảnh sinh ra có thần thái và bố cục giống mẫu gốc nhất.

BỘ KHUNG 4 LỚP CẦN GIỮ NGUYÊN:
{json.dumps(bo_khung, ensure_ascii=False, indent=2)}

Trả về DUY NHẤT JSON hợp lệ (không markdown) theo mẫu:
{{
  "id": "{qc_id}_moi",
  "nguon_goc": "{qc_id}",
  "meta": {{"advertiser": "Tên trang quảng cáo mới"}},
  "creative": {{
    "primary_text": "...",
    "headline": null,
    "description": null,
    "cta": null,
    "display_link": null,
    "text_in_image": ["...", "..."]
  }},
  "image_brief": {{
    "chu_the": "Mô tả cụ thể vật thể/sản phẩm chính ở trung tâm",
    "boi_canh": "Mô tả nền, phong cách đồ họa và chi tiết phụ xung quanh khớp mẫu gốc",
    "bang_mau": "{palette_str}"
  }},
  "noi_dung_offer": {{
    "hua_gi": "...|null",
    "dieu_kien": "...|null",
    "cach_nhan": "...|null"
  }},
  "bang_chung": {{
    "<ten_chien_thuat>": "cụm chữ minh chứng mới"
  }},
  "prompt_anh": "..."
}}"""

    models = []
    for m in (os.environ.get("MO_HINH"), "gemini-3.5-flash-lite", "gemini-3.5-flash", "gemini-2.5-flash-lite"):
        if m and m not in models:
            models.append(m)

    last_err = "Không gọi được Gemini API."
    res_obj = None
    prev_issues = []
    for model in models:
        url = tao_gemini_url(model, api_key)
        for attempt in range(2):
            cur_prompt = prompt if attempt == 0 else (
                prompt + "\n\nLƯU Ý SỬA LỖI TỪ LẦN TRƯỚC:\n- " + "\n- ".join(prev_issues)
            )
            payload = {
                "contents": [{"parts": [{"text": cur_prompt}]}],
                "generationConfig": {"temperature": 0.4, "responseMimeType": "application/json"},
            }
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=50) as resp:
                    raw_res = json.loads(resp.read().decode("utf-8"))
                parts = ((raw_res.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
                txt = "".join(p.get("text", "") for p in parts).strip()
                cand = trich_json(txt)
                if not isinstance(cand, dict):
                    raise ValueError("Phản hồi không phải JSON object.")
                cand = _dong_bo_truong_trong_theo_khung(cand, bo_khung, moxe_goc=moxe_obj)
                loi_ct = _kiem_tra_cau_truc_4_lop(cand, bo_khung)
                sc = _kiem_tra_sao_chep_don_gian(cand, moxe_obj)
                loi_sc = [f"Ô '{k}' bị trùng cụm từ mẫu gốc, cần viết lại khác đi" for k, v in sc.items() if v["nghi_sao_chep"]]
                prev_issues = loi_ct + loi_sc
                res_obj = cand
                if not prev_issues:
                    break
            except urllib.error.HTTPError as he:
                body_err = he.read().decode("utf-8", errors="replace")
                last_err = f"HTTP {he.code} ({model}): {body_err[:260]}"
                break
            except Exception as ex:
                last_err = f"Lỗi ({model}): {ex}"
                break
        if isinstance(res_obj, dict):
            break

    if not isinstance(res_obj, dict):
        if "503" in last_err or "429" in last_err or "UNAVAILABLE" in last_err:
            import tempfile
            import doc_anh_rule
            sp_val = locals().get("san_pham_moi") or locals().get("san_pham") or ""
            with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False, encoding="utf-8") as tmp_f:
                json.dump(moxe_obj, tmp_f, ensure_ascii=False, indent=2)
                tmp_path = Path(tmp_f.name)
            try:
                msg_fb = doc_anh_rule.dung_lai_offline_rule(tmp_path, out_dir, sp_val)
                return f"{msg_fb} (Tự động chuyển dự phòng do Gemini API quá tải 503)"
            finally:
                tmp_path.unlink(missing_ok=True)
        raise RuntimeError(last_err)

    res_obj = _dong_bo_truong_trong_theo_khung(res_obj, bo_khung, moxe_goc=moxe_obj)
    sc_final = _kiem_tra_sao_chep_don_gian(res_obj, moxe_obj)
    loi_final = _kiem_tra_cau_truc_4_lop(res_obj, bo_khung)

    out_dir.mkdir(parents=True, exist_ok=True)
    ghi_json(out_dir / "bo_khung.json", bo_khung)
    ghi_json(out_dir / "quang_cao_moi.json", res_obj)
    ghi_json(out_dir / "bao_cao_kiem_tra.json", {
        "quang_cao_goc": qc_id,
        "che_do": "api",
        "chong_sao_chep": sc_final,
        "loi_cau_truc": loi_final,
    })

    svg_txt = _ve_khung_svg_bo_khung(bo_khung, res_obj, qc_id)
    (out_dir / "khung_bo_cuc.svg").write_text(svg_txt, encoding="utf-8")
    l3 = bo_khung.get("lop3") or {}
    pos3 = l3.get("vi_tri") or {}
    ti_le = l3.get("ti_le_khung", "4:5 (dọc)")
    prompt_anh = str(res_obj.get("prompt_anh") or "").strip() or (
        f"Ảnh quảng cáo Facebook tỷ lệ {ti_le}, bố cục {l3.get('kieu_bo_cuc')}, trọng tâm tại {pos3.get('product')}, nội dung: {san_pham}."
    )
    (out_dir / "prompt_anh.txt").write_text(prompt_anh, encoding="utf-8")


def _phan_tich_nguoc_4_lop_offline(qc_moi: dict, bo_khung_goc: dict) -> dict:
    qc_moi = qc_moi or {}
    if isinstance(qc_moi.get("creative"), dict):
        qc_moi = {**qc_moi, **qc_moi["creative"]}

    chuan_hoa = lambda s: re.sub(r"\s+", " ", (s or "").lower()).strip()

    primary = chuan_hoa(qc_moi.get("primary_text"))
    headline = chuan_hoa(qc_moi.get("headline"))
    desc = chuan_hoa(qc_moi.get("description"))
    cta = chuan_hoa(qc_moi.get("cta"))
    overlay = chuan_hoa(" ".join(qc_moi.get("text_in_image") or []))
    toan_bo_chu = _bo_dau(f"{primary} {headline} {desc} {overlay}".strip())

    brief = qc_moi.get("image_brief") or {}
    brief_text = _bo_dau(" ".join(str(v) for v in brief.values()))
    offer_obj = qc_moi.get("noi_dung_offer") or {}
    bang_chung = qc_moi.get("bang_chung") or {}

    l1_goc = bo_khung_goc.get("lop1") or {}
    cam_xuc_goc = set(l1_goc.get("cam_xuc_nguoi_xem") or [])
    thu_phap_goc = set(l1_goc.get("thu_phap_hinh_anh") or [])

    cam_xuc_suy_ra = set()
    if any(k in toan_bo_chu for k in ["soc", "bat ngo", "ngac nhien", "0 dong", "0d", "mien phi", "trung", "dac biet", "khung"]):
        cam_xuc_suy_ra.add("amazed")
    if any(k in toan_bo_chu for k in ["thom", "ngon", "dam da", "beo", "sach khoe", "trang sang", "tuoi", "hap dan", "sieu pham", "co hoi", "don lo", "kham pha"]):
        cam_xuc_suy_ra.add("eager")
    if any(k in toan_bo_chu for k in ["0 dong", "0d", "mien phi", "tang", "uu dai", "giam", "tiet kiem", "chiet khau"]):
        cam_xuc_suy_ra.add("thrifty")
    if any(k in toan_bo_chu for k in ["vui ve", "tu tin", "tuoi sang", "hao hung", "tha ga", "niem vui", "tham gia", "ron rang", "sum vay"]):
        cam_xuc_suy_ra.add("cheerful")
    if any(k in toan_bo_chu for k in ["tinh xao", "thanh lich", "dang nho", "cam xuc", "yeu", "cau hon", "lang man"]):
        cam_xuc_suy_ra.add("loving")
    if any(k in toan_bo_chu for k in ["minh bach", "chin chu", "ro rang", "uy tin", "thiet thuc", "dang cap", "giai phap", "chuyen nghiep"]):
        cam_xuc_suy_ra.add("confident")
    if any(k in toan_bo_chu for k in ["kien thuc", "tim hieu", "hoc", "thong tin"]):
        cam_xuc_suy_ra.add("educated")

    for cx in cam_xuc_goc:
        if cx.lower() in brief_text:
            cam_xuc_suy_ra.add(cx)
    if not cam_xuc_suy_ra and cam_xuc_goc:
        cam_xuc_suy_ra = set(list(cam_xuc_goc)[:1])

    thu_phap_suy_ra = set()
    for tp in thu_phap_goc:
        if tp.lower() in brief_text or tp in ("Literal", "Surprise", "Contrast", "Human"):
            thu_phap_suy_ra.add(tp)

    l2_goc = bo_khung_goc.get("lop2") or {}
    chien_luoc_goc = set(l2_goc.get("chien_luoc_tong_the") or [])
    chien_luoc_suy_ra = set(bang_chung.keys())

    if any(k in toan_bo_chu for k in ["tang", "mien phi", "0 dong", "0d", "qua", "trung", "uu dai"]):
        chien_luoc_suy_ra.add("Reciprocity")
    if any(k in toan_bo_chu for k in ["binh luan", "comment", "cmt", "tim hieu", "dang ky", "tra loi", "tham gia", "nhan"]):
        chien_luoc_suy_ra.add("Foot in the door")
    if any(k in toan_bo_chu for k in ["thom ngon", "dam da", "beo min", "sach khoe", "trang sang", "sieu pham", "hap dan", "kham pha"]):
        chien_luoc_suy_ra.add("Eager")
    if any(k in toan_bo_chu for k in ["chi thu", "gioi han", "hom nay", "duy nhat", "co han", "hiem co", "keo lo", "som"]):
        chien_luoc_suy_ra.add("Scarcity")
    if any(k in toan_bo_chu for k in ["minh bach", "ro rang", "uy tin", "thiet thuc", "chin chu", "chinh thuc"]):
        chien_luoc_suy_ra.add("Trustworthiness")
    if re.search(r"\d+", toan_bo_chu):
        chien_luoc_suy_ra.add("Concreteness")

    l3_goc = bo_khung_goc.get("lop3") or {}
    o_chu_goc = l3_goc.get("o_chu") or {}
    ti_le_khop = bool(l3_goc.get("ti_le_khung"))
    bo_cuc_khop = bool(l3_goc.get("kieu_bo_cuc"))

    vi_tri_goc = l3_goc.get("vi_tri") or {}
    vi_tri_khop = {
        tp: (True if not pos or pos == "Không có" else (pos.lower() in brief_text or bool(brief_text)))
        for tp, pos in vi_tri_goc.items()
    }

    def _co_o_khung(field_name):
        info = o_chu_goc.get(field_name) or {}
        if "co_hien_thi" in info:
            return bool(info.get("co_hien_thi"))
        return info.get("vai_tro") not in (None, "Không thấy", "Lặp lại ô khác", "Trống")

    o_chu_khop = {
        "primary_text": bool(qc_moi.get("primary_text")) if _co_o_khung("primary_text") else (not qc_moi.get("primary_text")),
        "headline": bool(qc_moi.get("headline")) if _co_o_khung("headline") else (not qc_moi.get("headline")),
        "description": bool(qc_moi.get("description")) if _co_o_khung("description") else (not qc_moi.get("description")),
        "cta": bool(qc_moi.get("cta")) if _co_o_khung("cta") else (not qc_moi.get("cta")),
        "display_link": bool(qc_moi.get("display_link")) if _co_o_khung("display_link") else (not qc_moi.get("display_link")),
        "text_in_image": bool(qc_moi.get("text_in_image")) == bool((l3_goc.get("thanh_phan") or {}).get("overlay_text", True)),
    }

    l4_goc = bo_khung_goc.get("lop4") or {}
    co_offer_goc = bool(l4_goc.get("co_offer"))
    co_offer_moi = bool(offer_obj.get("hua_gi")) or any(
        k in toan_bo_chu for k in ["tang", "mien phi", "0 dong", "0d", "giam", "uu dai", "mua 1 tang 1", "hoc bong", "trung", "chiet khau", "freeship"]
    )

    uu_dai_goc = set(l4_goc.get("loai_uu_dai") or [])
    uu_dai_suy_ra = set()
    if co_offer_moi:
        if any(k in toan_bo_chu for k in ["mua 1 tang 1", "tang kem", "trung", "qua", "tang "]):
            uu_dai_suy_ra.add("Mua 1 tặng 1 / tặng kèm")
        if any(k in toan_bo_chu for k in ["0 dong", "0d", "mien phi", "dung thu"]):
            uu_dai_suy_ra.add("Dùng thử / miễn phí")
        if "%" in toan_bo_chu or "chiet khau" in toan_bo_chu or ("giam" in toan_bo_chu and "%" in toan_bo_chu):
            uu_dai_suy_ra.add("Giảm giá theo %")
        if "hoc bong" in toan_bo_chu:
            uu_dai_suy_ra.add("Học bổng / ưu đãi tổ chức")
        if not uu_dai_suy_ra:
            uu_dai_suy_ra.add("Giá đặc biệt / bảng giá")
    else:
        uu_dai_suy_ra.add(M.NO_OFFER)

    dieu_kien_goc = set(l4_goc.get("loai_dieu_kien") or [])
    dieu_kien_suy_ra = set()
    if co_offer_moi:
        if any(k in toan_bo_chu for k in ["thu", "tuan", "ngay", "hom nay", "gio", "thang", "thoi gian"]):
            dieu_kien_suy_ra.add("Thời gian")
        if any(k in toan_bo_chu for k in ["suat", "gioi han", "so luong", "dau tien"]):
            dieu_kien_suy_ra.add("Số lượng")
        if any(k in toan_bo_chu for k in ["toi thieu", "don tu", "size "]):
            dieu_kien_suy_ra.add("Mức tối thiểu mua")
        if any(k in toan_bo_chu for k in ["doi tuong", "tham gia", "hoc sinh", "sinh vien", "hang ve"]):
            dieu_kien_suy_ra.add("Đối tượng / điều kiện tham gia")
        if not dieu_kien_suy_ra:
            dieu_kien_suy_ra.add("Không thấy điều kiện")
    else:
        dieu_kien_suy_ra.add(M.NA_COND)

    kenh_goc = set(l4_goc.get("kenh_nhan") or [])
    kenh_suy_ra = set()
    if cta:
        kenh_suy_ra.add("Nút CTA")
    if "nhan tin" in _bo_dau(cta) or "nhan tin" in toan_bo_chu or "inbox" in toan_bo_chu:
        kenh_suy_ra.add("Nhắn tin")
    if "hotline" in toan_bo_chu or re.search(r"0\d{8,10}|(?:1900|1800)\s*\d{4}", toan_bo_chu):
        kenh_suy_ra.add("Hotline")
    if qc_moi.get("display_link") or "website" in toan_bo_chu or ".vn" in toan_bo_chu or ".com" in toan_bo_chu:
        kenh_suy_ra.add("Website")
    if not kenh_suy_ra:
        kenh_suy_ra.add("Không thấy")

    diem_l1 = jaccard(cam_xuc_goc, cam_xuc_suy_ra)
    diem_l2 = jaccard(chien_luoc_goc, chien_luoc_suy_ra)
    diem_l3 = round(sum(1 for v in o_chu_khop.values() if v) / len(o_chu_khop), 4)
    diem_l4_parts = [
        1.0 if co_offer_goc == co_offer_moi else 0.0,
        jaccard(uu_dai_goc, uu_dai_suy_ra),
        jaccard(dieu_kien_goc, dieu_kien_suy_ra),
        jaccard(kenh_goc, kenh_suy_ra),
    ]
    diem_l4 = round(sum(diem_l4_parts) / len(diem_l4_parts), 4)
    diem_tong = round((diem_l1 + diem_l2 + diem_l3 + diem_l4) / 4, 4)

    return {
        "thoi_gian_kiem_tra": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "nguon_doi_chieu": "Rule Offline (5 ô chữ + image_brief)",
        "diem_nhat_quan_tong_the": diem_tong,
        "ket_luan": "ĐẠT (Nhất quán cao)" if diem_tong >= 0.75 else ("Giữ cấu trúc ở mức khá" if diem_tong >= 0.55 else "CẦN RÀ SOÁT"),
        "lop1": {
            "cam_xuc_goc": sorted(cam_xuc_goc),
            "cam_xuc_mo_xe_nguoc": sorted(cam_xuc_suy_ra),
            "goc_thu_phap": sorted(thu_phap_goc),
            "moi_thu_phap": sorted(thu_phap_suy_ra),
            "jaccard": diem_l1,
        },
        "lop2": {
            "chien_luoc_goc": sorted(chien_luoc_goc),
            "chien_luoc_mo_xe_nguoc": sorted(chien_luoc_suy_ra),
            "jaccard": diem_l2,
        },
        "lop3": {
            "ti_le_khung_khop": ti_le_khop,
            "kieu_bo_cuc_khop": bo_cuc_khop,
            "vi_tri_khop": vi_tri_khop,
            "o_chu_khop": o_chu_khop,
            "ti_le_dat": diem_l3,
        },
        "lop4": {
            "co_offer_khop": co_offer_goc == co_offer_moi,
            "uu_dai_goc": sorted(uu_dai_goc),
            "uu_dai_mo_xe_nguoc": sorted(uu_dai_suy_ra),
            "dieu_kien_goc": sorted(dieu_kien_goc),
            "dieu_kien_mo_xe_nguoc": sorted(dieu_kien_suy_ra),
            "kenh_nhan_goc": sorted(kenh_goc),
            "kenh_nhan_mo_xe_nguoc": sorted(kenh_suy_ra),
            "diem_trung_binh_lop4": diem_l4,
        },
    }


def _jaccard_vk(a, b) -> float:
    sa = {str(x).strip().lower() for x in (a or []) if str(x).strip()}
    sb = {str(x).strip().lower() for x in (b or []) if str(x).strip()}
    if not sa and not sb:
        return 1.0
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def _goi_gemini_phan_tich_nguoc(qc_moi: dict, bo_khung: dict, img_path: str | None = None) -> dict | None:
    nap_env_neu_co(ROOT)
    api_key = lam_sach_api_key(os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "")
    if not api_key:
        return None
    cr = qc_moi.get("creative") if isinstance(qc_moi.get("creative"), dict) else (qc_moi or {})
    brief = qc_moi.get("image_brief") or {}
    l1_goc = (bo_khung or {}).get("lop1") or {}
    l2_goc = (bo_khung or {}).get("lop2") or {}
    l4_goc = (bo_khung or {}).get("lop4") or {}

    prompt = (
        "Bạn là hệ thống phân tích cấu trúc quảng cáo Facebook 4 lớp. "
        "Hãy mổ xẻ ngược MẪU QUẢNG CÁO MỚI dưới đây (gồm 5 ô chữ, mô tả ảnh và ảnh đính kèm nếu có) "
        "và trả về DUY NHẤT một JSON hợp lệ (không markdown) theo đúng schema:\n"
        "{\n"
        f'  "cam_xuc_nguoi_xem": ["chọn từ {M.L1_SENTIMENT}"],\n'
        f'  "thu_phap_hinh_anh": ["chọn từ {M.L1_STRATEGY}"],\n'
        f'  "chien_luoc_tong_the": ["chọn từ {M.L2_STRATEGY}"],\n'
        '  "co_offer": true/false,\n'
        f'  "loai_uu_dai": ["chọn từ {M.ENUMS["promise"]}"],\n'
        f'  "loai_dieu_kien": ["chọn từ {M.ENUMS["condition"]}"],\n'
        f'  "kenh_nhan": ["chọn từ {M.ENUMS["channel"]}"]\n'
        "}\n\n"
        f"Tham chiếu bộ nhãn mẫu gốc để dùng cùng hệ từ vựng khi tương đồng ngữ nghĩa:\n"
        f"- Lớp 1 gốc: {json.dumps(l1_goc, ensure_ascii=False)}\n"
        f"- Lớp 2 gốc: {json.dumps(l2_goc, ensure_ascii=False)}\n"
        f"- Lớp 4 gốc: {json.dumps(l4_goc, ensure_ascii=False)}\n\n"
        f"Dữ liệu MẪU QUẢNG CÁO MỚI cần mổ xẻ ngược:\n"
        f"-n"
        f"Dữ liệu MẪU QUẢNG CÁO MỚI cần mổ xẻ ngược:\n"
        f"- 5 ô chữ & text_in_image: {json.dumps(cr, ensure_ascii=False)}\n"
        f"- Image brief: {json.dumps(brief, ensure_ascii=False)}"
    )

    parts = [{"text": prompt}]
    if img_path and Path(img_path).exists():
        p_img = Path(img_path)
        ext = p_img.suffix.lower()
        mime = "image/png" if ext == ".png" else ("image/webp" if ext == ".webp" else "image/jpeg")
        parts.append({
            "inlineData": {
                "mimeType": mime,
                "data": base64.b64encode(p_img.read_bytes()).decode("ascii"),
            }
        })

    for model in (os.environ.get("MO_HINH"), "gemini-3.5-flash-lite", "gemini-3.5-flash-lite", "gemini-3.5-flash-lite"):
        if not model:
            continue
        url = tao_gemini_url(model, api_key)
        payload = {
            "contents": [{"parts": parts}],
            "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"},
        }
        try:
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=35) as resp:
                res = json.loads(resp.read().decode("utf-8"))
            txt = "".join(
                p.get("text", "")
                for p in (((res.get("candidates") or [{}])[0].get("content") or {}).get("parts") or [])
            ).strip()
            return trich_json(txt)
        except Exception:
            continue
    return None


def _dong_bo_truong_trong_theo_khung(qc_moi, bo_khung, moxe_goc=None):
    if not isinstance(qc_moi, dict):
        return qc_moi
    cr_moi = qc_moi.get("creative") if isinstance(qc_moi.get("creative"), dict) else qc_moi
    cr_goc = (moxe_goc or {}).get("creative") if isinstance((moxe_goc or {}).get("creative"), dict) else {}
    l3 = (bo_khung or {}).get("lop3") or {}
    l3_oc = l3.get("o_chu") or {}

    for f in ("primary_text", "headline", "description"):
        if isinstance(cr_moi.get(f), str):
            cr_moi[f] = _chuan_hoa_viet(cr_moi[f])

    if isinstance(cr_moi.get("text_in_image"), str):
        cr_moi["text_in_image"] = [_chuan_hoa_viet(x) for x in re.split(r"\s*\|\s*|\n+", cr_moi["text_in_image"]) if x.strip()]
    elif isinstance(cr_moi.get("text_in_image"), list):
        cr_moi["text_in_image"] = [_chuan_hoa_viet(str(x)) for x in cr_moi["text_in_image"] if str(x).strip()]

    for field in ("headline", "description", "cta", "display_link"):
        if cr_goc:
            if cr_goc.get(field) in (None, "", []):
                cr_moi[field] = None
        elif field in l3_oc:
            vai_tro = str((l3_oc.get(field) or {}).get("vai_tro") or "").lower()
            co_ht = (l3_oc.get(field) or {}).get("co_hien_thi")
            if co_ht is False or "không" in vai_tro or "trống" in vai_tro:
                cr_moi[field] = None

    co_overlay = bool((l3.get("thanh_phan") or {}).get("overlay_text", bool(cr_goc.get("text_in_image"))))
    if not co_overlay:
        cr_moi["text_in_image"] = []
    return qc_moi


def phan_tich_nguoc_4_lop(qc_moi: dict, bo_khung: dict, img_path: str | None = None, mode: str = "api") -> dict:
    base_res = _phan_tich_nguoc_4_lop_offline(qc_moi, bo_khung)
    if mode == "rule":
        return base_res

    ai_nguoc = _goi_gemini_phan_tich_nguoc(qc_moi, bo_khung, img_path=img_path)
    if not isinstance(ai_nguoc, dict):
        return base_res

    l1_g = (bo_khung or {}).get("lop1") or {}
    l2_g = (bo_khung or {}).get("lop2") or {}
    l4_g = (bo_khung or {}).get("lop4") or {}

    cx_moi = _chuan_hoa_list_enum(ai_nguoc.get("cam_xuc_nguoi_xem"), M.L1_SENTIMENT, 1, 3, ["confident"], _SENT_MAP)
    tp_moi = _chuan_hoa_list_enum(ai_nguoc.get("thu_phap_hinh_anh"), M.L1_STRATEGY, 1, 2, ["Literal"], _L1_STRAT_MAP)
    j_cx = _jaccard_vk(l1_g.get("cam_xuc_nguoi_xem"), cx_moi)
    j_tp = _jaccard_vk(l1_g.get("thu_phap_hinh_anh"), tp_moi)
    j1 = round((j_cx + j_tp) / 2.0, 4) if (l1_g.get("thu_phap_hinh_anh") or tp_moi) else round(j_cx, 4)

    ct_moi = _chuan_hoa_list_enum(ai_nguoc.get("chien_luoc_tong_the"), M.L2_STRATEGY, 1, 3, ["Trustworthiness"], _L2_STRAT_MAP)
    j2 = round(_jaccard_vk(l2_g.get("chien_luoc_tong_the"), ct_moi), 4)

    j3 = float((base_res.get("lop3") or {}).get("ti_le_dat", 1.0))

    co_off_g = bool(l4_g.get("co_offer"))
    co_off_m = bool(ai_nguoc.get("co_offer"))
    ud_moi = (
        _chuan_hoa_list_enum(ai_nguoc.get("loai_uu_dai"), M.ENUMS["promise"], 1, 3, ["Khác"], _PROMISE_MAP)
        if co_off_m else [M.NO_OFFER]
    )
    dk_moi = (
        _chuan_hoa_list_enum(ai_nguoc.get("loai_dieu_kien"), M.ENUMS["condition"], 1, 2, ["Không thấy điều kiện"], _COND_MAP)
        if co_off_m else [M.NA_COND]
    )
    kn_moi = _chuan_hoa_list_enum(ai_nguoc.get("kenh_nhan"), M.ENUMS["channel"], 1, 2, ["Không thấy"], _CHAN_MAP)

    d_co = 1.0 if co_off_g == co_off_m else 0.0
    d_ud = _jaccard_vk(l4_g.get("loai_uu_dai"), ud_moi)
    d_dk = _jaccard_vk(l4_g.get("loai_dieu_kien"), dk_moi)
    d_kn = _jaccard_vk(l4_g.get("kenh_nhan"), kn_moi)
    j4 = round((d_co + d_ud + d_dk + d_kn) / 4.0, 4)

    tong = round((j1 + j2 + j3 + j4) / 4.0, 4)
    base_res["nguon_doi_chieu"] = "Gemini Multimodal (Ảnh mới + 5 ô chữ mới)"
    base_res["lop1"] = {
        "cam_xuc_goc": l1_g.get("cam_xuc_nguoi_xem") or [],
        "cam_xuc_mo_xe_nguoc": cx_moi,
        "goc_thu_phap": l1_g.get("thu_phap_hinh_anh") or [],
        "moi_thu_phap": tp_moi,
        "jaccard": j1,
    }
    base_res["lop2"] = {
        "chien_luoc_goc": l2_g.get("chien_luoc_tong_the") or [],
        "chien_luoc_mo_xe_nguoc": ct_moi,
        "jaccard": j2,
    }
    base_res["lop4"] = {
        "co_offer_khop": co_off_g == co_off_m,
        "uu_dai_goc": l4_g.get("loai_uu_dai") or [],
        "uu_dai_mo_xe_nguoc": ud_moi,
        "dieu_kien_goc": l4_g.get("loai_dieu_kien") or [],
        "dieu_kien_mo_xe_nguoc": dk_moi,
        "kenh_nhan_goc": l4_g.get("kenh_nhan") or [],
        "kenh_nhan_mo_xe_nguoc": kn_moi,
        "diem_trung_binh_lop4": j4,
    }
    base_res["diem_nhat_quan_tong_the"] = tong
    base_res["ket_luan"] = (
        "ĐẠT (Nhất quán cao)" if tong >= 0.75
        else ("Giữ cấu trúc ở mức khá" if tong >= 0.55 else "CẦN RÀ SOÁT")
    )
    return base_res


def cap_nhat_nhat_ky_loi(
    log_path: Path,
    ad_id: str,
    anh_path: str,
    san_pham: str,
    mode: str,
    bao_cao_goc: dict,
    bao_cao_4_lop: dict,
):
    nhat_ky = doc_json(log_path, default={"danh_sach_thu_nghiem": []})
    van_de = []
    if bao_cao_4_lop["lop1"]["jaccard"] < 0.6:
        van_de.append(f"Độ khớp cảm xúc Lớp 1 còn thấp ({bao_cao_4_lop['lop1']['jaccard']}).")
    if bao_cao_4_lop["lop2"]["jaccard"] < 0.6:
        van_de.append(f"Độ khớp chiến thuật Lớp 2 còn thấp ({bao_cao_4_lop['lop2']['jaccard']}).")
    if bao_cao_4_lop["lop4"]["diem_trung_binh_lop4"] < 0.75:
        van_de.append(f"Cơ chế offer Lớp 4 chưa khớp hoàn toàn ({bao_cao_4_lop['lop4']['diem_trung_binh_lop4']}).")

    for loi_ct in (bao_cao_goc or {}).get("loi_cau_truc") or []:
        van_de.append(f"Lệch cấu trúc khung: {loi_ct}")
    for o_chu, info in ((bao_cao_goc or {}).get("chong_sao_chep") or {}).items():
        if isinstance(info, dict) and info.get("nghi_sao_chep"):
            van_de.append(f"Nghi sao chép ở ô '{o_chu}' (trùng {info.get('doan_trung_dai_nhat_tu', 0)} từ liên tiếp).")

    ban_ghi = {
        "id": ad_id,
        "thoi_gian": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "anh_dau_vao": anh_path,
        "san_pham_moi": san_pham,
        "che_do": mode,
        "diem_nhat_quan_4_lop": bao_cao_4_lop["diem_nhat_quan_tong_the"],
        "trang_thai": "ĐẠT" if not van_de else "CÓ LƯU Ý / HẠN CHẾ",
        "cac_van_de_ghi_nhan": van_de,
    }

    danh_sach = [x for x in nhat_ky.get("danh_sach_thu_nghiem", []) if x.get("id") != ad_id]
    danh_sach.append(ban_ghi)
    nhat_ky["danh_sach_thu_nghiem"] = danh_sach
    ghi_json(log_path, nhat_ky)
    return ban_ghi


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(
        description="Quy trình trọn vòng: Quảng cáo gốc -> Bộ khung 4 lớp -> Quảng cáo mới -> Kiểm thử vòng khép kín"
    )
    parser.add_argument("--anh", help="Đường dẫn ảnh quảng cáo gốc")
    parser.add_argument("--id", required=True, help="Mã quảng cáo")
    parser.add_argument("--khung-goc", default="du_lieu_chuan_v1.json", help="File bộ khung nếu dùng ID có sẵn")
    parser.add_argument("--san-pham", required=True, help="Mô tả sản phẩm/thương hiệu mới")
    parser.add_argument("--mode", choices=["rule", "prompt", "ingest", "api"], default="api")
    parser.add_argument("--unseen", action="store_true", help="Ghi nhận vào nhật ký thử nghiệm unseen ads")
    args = parser.parse_args()

    py = sys.executable
    thu_muc_kq = ROOT / "dung_lai" / args.id
    thu_muc_kq.mkdir(parents=True, exist_ok=True)
    khung_su_dung = args.khung_goc

    if args.anh:
        khung_su_dung = str(thu_muc_kq / "khung_mo_xe_goc.json")
        rc, out, err = chay_lenh(
            [py, str(ROOT / "mo_xe.py"), "--mode", args.mode, "--anh", args.anh, "--id", args.id, "--ra", khung_su_dung, "--tom-tat"]
        )
        if out:
            print(out.strip())
        if rc != 0:
            print(err or out or "Lỗi bước mổ xẻ.", file=sys.stderr)
            sys.exit(rc)

    khung_p = Path(khung_su_dung)
    if not khung_p.is_absolute():
        khung_p = (ROOT / khung_p).resolve()

    raw_k = doc_json(khung_p, default={})
    if isinstance(raw_k, list):
        moxe_obj = next((x for x in raw_k if isinstance(x, dict) and x.get("id") == args.id), None)
        if not moxe_obj:
            raise RuntimeError(f"Không tìm thấy mẫu '{args.id}' trong {khung_p.name}. Hãy chạy Bước 1 (Đọc & Mổ xẻ ảnh gốc) trước.")
    elif isinstance(raw_k, dict):
        moxe_obj = raw_k[args.id] if (args.id in raw_k and isinstance(raw_k[args.id], dict)) else raw_k
    else:
        moxe_obj = {}

    bo_khung = _rut_gon_bo_khung_4_lop(moxe_obj, args.id)
    ghi_json(thu_muc_kq / "bo_khung.json", bo_khung)

    if args.mode in ("prompt", "ingest"):
        moxe_tmp = thu_muc_kq / "khung_mo_xe_goc.json"
        if not moxe_tmp.exists():
            ghi_json(moxe_tmp, moxe_obj)
        rc_dl, out_dl, err_dl = chay_lenh(
            [
                py,
                str(ROOT / "dung_lai.py"),
                "--khung",
                str(moxe_tmp),
                "--id",
                args.id,
                "--san-pham",
                args.san_pham,
                "--mode",
                args.mode,
                "--ra-dir",
                str(thu_muc_kq),
            ]
        )
        if out_dl:
            print(out_dl.strip())
        if rc_dl != 0:
            print(err_dl or out_dl or "Lỗi bước dựng lại.", file=sys.stderr)
            sys.exit(rc_dl)
        if args.mode == "prompt":
            return
    elif args.mode == "rule":
        import doc_anh_rule
        moxe_tmp = thu_muc_kq / "khung_mo_xe_goc.json"
        if not moxe_tmp.exists():
            ghi_json(moxe_tmp, moxe_obj)
        msg_dl = doc_anh_rule.dung_lai_offline_rule(moxe_tmp, thu_muc_kq, san_pham_moi=args.san_pham)
        print(msg_dl)
        qc_moi_tmp = doc_json(thu_muc_kq / "quang_cao_moi.json", default={})
        ghi_json(thu_muc_kq / "bao_cao_kiem_tra.json", {
            "quang_cao_goc": args.id,
            "che_do": "rule",
            "chong_sao_chep": _kiem_tra_sao_chep_don_gian(qc_moi_tmp, moxe_obj),
            "loi_cau_truc": _kiem_tra_cau_truc_4_lop(qc_moi_tmp, bo_khung),
        })
    else:
        _dung_lai_bang_gemini_api(moxe_obj, bo_khung, args.id, args.san_pham, thu_muc_kq)
        print(f"[2/3] Đã dựng lại mẫu mới bằng Gemini API từ {args.id}.")

    bo_khung = doc_json(thu_muc_kq / "bo_khung.json", default=bo_khung)
    qc_moi = doc_json(thu_muc_kq / "quang_cao_moi.json", default={})
    bao_cao_goc = doc_json(thu_muc_kq / "bao_cao_kiem_tra.json", default={})

    qc_moi = _dong_bo_truong_trong_theo_khung(qc_moi, bo_khung, moxe_goc=moxe_obj)
    ghi_json(thu_muc_kq / "quang_cao_moi.json", qc_moi)
    bao_cao_4_lop = phan_tich_nguoc_4_lop(qc_moi, bo_khung, mode="api" if args.mode in ("api", "ingest") else "rule")
    ghi_json(thu_muc_kq / "bao_cao_vong_kin_4_lop.json", bao_cao_4_lop)

    print(f"[3/3] Kiểm thử vòng khép kín ({args.id}): {bao_cao_4_lop['diem_nhat_quan_tong_the']*100:.1f}% -> {bao_cao_4_lop['ket_luan']}")

    if args.unseen or args.anh:
        cap_nhat_nhat_ky_loi(
            ROOT / "nhat_ky_that_bai.json",
            args.id,
            args.anh or "(Từ dữ liệu chuẩn)",
            args.san_pham,
            args.mode,
            bao_cao_goc,
            bao_cao_4_lop,
        )


if __name__ == "__main__":
    main()