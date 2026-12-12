#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Giao diện Web Demo: Mổ xẻ & Dựng lại Quảng cáo Facebook (Cấu trúc 4 Lớp).
Hỗ trợ đầy đủ cả chế độ 'api' (Gemini Multimodal + tham chiếu ảnh gốc + dàn chữ banner tiếng Việt)
và 'rule' (EasyOCR tiếng Việt đa vùng + hình học 3x3 offline).
"""

import base64
import html
import importlib
import io
import json
import os
import re
import subprocess
import sys
import textwrap
import threading
import traceback
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from chay_tron_vong import phan_tich_nguoc_4_lop
from mo_xe import lam_sach_api_key, nap_env_neu_co, tao_gemini_url

ROOT = Path(__file__).resolve().parent
nap_env_neu_co(ROOT)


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


def danh_sach_id_co_san() -> list[str]:
    ids = []
    thu_muc_dl = ROOT / "dung_lai"
    if thu_muc_dl.exists():
        for p in sorted(thu_muc_dl.iterdir()):
            if p.is_dir():
                ids.append(p.name)

    du_lieu = doc_json(ROOT / "du_lieu_chuan_v1.json", default={})
    if isinstance(du_lieu, dict):
        for k, v in du_lieu.items():
            if isinstance(v, list):
                for item in v:
                    if isinstance(item, dict) and item.get("id") and item["id"] not in ids:
                        ids.append(item["id"])
            elif isinstance(v, dict) and ("layer1" in v or "lop1" in v) and k not in ids:
                ids.append(k)
    elif isinstance(du_lieu, list):
        for item in du_lieu:
            if isinstance(item, dict) and item.get("id") and item["id"] not in ids:
                ids.append(item["id"])

    return ids or ["QC_TEST", "QC01"]


def tim_mau_trong_du_lieu_chuan(ad_id: str) -> dict:
    du_lieu = doc_json(ROOT / "du_lieu_chuan_v1.json", default=[])
    if isinstance(du_lieu, list):
        for item in du_lieu:
            if isinstance(item, dict) and item.get("id") == ad_id:
                return item
    elif isinstance(du_lieu, dict):
        if ad_id in du_lieu and isinstance(du_lieu[ad_id], dict):
            return du_lieu[ad_id]
        for v in du_lieu.values():
            if isinstance(v, list):
                for item in v:
                    if isinstance(item, dict) and item.get("id") == ad_id:
                        return item
    return {}


def tim_anh_goc_cua_id(ad_id: str, moxe_obj: dict | None = None) -> Path | None:
    for ext in (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"):
        cand = ROOT / "anh_test" / f"{ad_id}{ext}"
        if cand.exists():
            return cand
    if isinstance(moxe_obj, dict):
        img_f = (moxe_obj.get("creative") or {}).get("image_file")
        if img_f:
            for base in (ROOT, ROOT / "images", ROOT / "anh_test"):
                p = base / Path(img_f).name if base != ROOT else ROOT / img_f
                if p.exists():
                    return p
    return None


def tim_anh_moi_cua_id(ad_id: str) -> Path | None:
    out_dir = ROOT / "dung_lai" / ad_id
    for ext in (".png", ".jpg", ".jpeg", ".webp"):
        cand = out_dir / f"anh_quang_cao_moi{ext}"
        if cand.exists():
            return cand
    return None


def _lay_ti_le_khung(bo_khung: dict) -> tuple[str, int, int]:
    l3 = (bo_khung or {}).get("lop3") or {}
    ti_le = str(l3.get("ti_le_khung") or "")
    if "4:5" in ti_le:
        return "3:4", 896, 1120
    if "9:16" in ti_le:
        return "9:16", 768, 1344
    if "1.91:1" in ti_le or "16:9" in ti_le or "ngang" in ti_le.lower():
        return "16:9", 1344, 768
    return "1:1", 1024, 1024


def _http_post_json(url: str, payload: dict, timeout: int = 60) -> dict:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _cat_vung_anh_media(img_path: Path | None) -> tuple[bytes | None, list[tuple[int, int, int]]]:
    """Cắt bỏ phần khung trắng Facebook phía trên (kể cả primary text dài) và thanh chân trang/tương tác bên dưới để lấy đúng vùng ảnh media gốc + bảng màu thật."""
    if not img_path or not img_path.exists():
        return None, []
    try:
        from PIL import Image
        with Image.open(img_path) as im:
            rgb = im.convert("RGB")
            w, h = rgb.size
            sw, sh = 120, 200
            small = rgb.resize((sw, sh), Image.Resampling.NEAREST)
            px = list(small.getdata())

            runs = []
            cur_start = None
            for y in range(sh):
                whites = sum(1 for x in range(6, sw - 6) if min(px[y * sw + x]) >= 238)
                grays = sum(
                    1 for x in range(6, sw - 6)
                    if 228 <= (px[y * sw + x][0] + px[y * sw + x][1] + px[y * sw + x][2]) / 3.0 <= 248
                    and max(px[y * sw + x]) - min(px[y * sw + x]) <= 10
                )
                ew = sum(1 for x in (1, 2, 3, sw - 4, sw - 3, sw - 2) if min(px[y * sw + x]) >= 238) / 6.0
                wr = whites / max(sw - 12, 1)
                gr = grays / max(sw - 12, 1)
                is_footer_gray = (y > int(sh * 0.68)) and (gr >= 0.55)
                is_text_white = (wr >= 0.52) and (ew >= 0.65)
                is_media = (not is_footer_gray) and (not is_text_white) and (wr < 0.72)
                if is_media:
                    if cur_start is None:
                        cur_start = y
                else:
                    if cur_start is not None:
                        runs.append((cur_start, y))
                        cur_start = None
            if cur_start is not None:
                runs.append((cur_start, sh))

            merged = []
            for st, en in runs:
                if merged and st - merged[-1][1] <= 1:
                    merged[-1] = (merged[-1][0], en)
                else:
                    merged.append((st, en))

            valid = [r for r in merged if (r[1] - r[0]) >= int(sh * 0.16)]
            if valid:
                best = max(valid, key=lambda r: r[1] - r[0])
                top_px = int(h * (best[0] / sh))
                bot_px = int(h * (best[1] / sh))
            else:
                top_px, bot_px = 0, h

            if bot_px - top_px < int(h * 0.18):
                top_px, bot_px = 0, h

            media = rgb.crop((0, top_px, w, bot_px))
            quant = media.resize((80, 80)).quantize(colors=4).convert("RGB")
            colors_cnt = sorted(quant.getcolors(6400) or [], key=lambda x: -x[0])
            palette = [c for _, c in colors_cnt[:3]]

            buf = io.BytesIO()
            media.save(buf, format="JPEG", quality=90)
            return buf.getvalue(), palette
    except Exception:
        return None, []


def _load_vn_font(size: int, bold: bool = False):
    from PIL import ImageFont

    candidates = (
        [
            r"C:\Windows\Fonts\segoeuib.ttf",
            r"C:\Windows\Fonts\arialbd.ttf",
            r"C:\Windows\Fonts\tahomabd.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ]
        if bold
        else [
            r"C:\Windows\Fonts\segoeui.ttf",
            r"C:\Windows\Fonts\arial.ttf",
            r"C:\Windows\Fonts\tahoma.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
    )
    for fp in candidates:
        if Path(fp).exists():
            try:
                return ImageFont.truetype(fp, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def _parse_hex_colors(brief: dict, fallback_rgb: list[tuple[int, int, int]] | None = None) -> tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]]:
    raw = json.dumps(brief or {}, ensure_ascii=False)
    hexes = re.findall(r"#([0-9a-fA-F]{6})", raw)
    rgb_list = [(int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)) for h in hexes]
    if not rgb_list and fallback_rgb:
        rgb_list = list(fallback_rgb)
    if len(rgb_list) >= 3:
        return rgb_list[0], rgb_list[1], rgb_list[2]
    if len(rgb_list) == 2:
        return rgb_list[0], rgb_list[1], (250, 204, 21)
    if len(rgb_list) == 1:
        c = rgb_list[0]
        c2 = (max(15, c[0] // 2), max(20, c[1] // 2), max(35, c[2] // 2))
        return c, c2, (251, 191, 36)
    return (253, 230, 138), (254, 249, 195), (220, 38, 38)


def _grid_box(pos_str: str, w: int, h: int, pad: int = 44) -> tuple[int, int, int, int]:
    p = (pos_str or "center").lower()
    col = 0 if ("left" in p or "trái" in p) else (2 if ("right" in p or "phải" in p) else 1)
    row = 0 if ("top" in p or "trên" in p) else (2 if ("bottom" in p or "dưới" in p) else 1)
    cw = (w - 2 * pad) // 3
    ch = (h - 2 * pad) // 3
    x1 = pad + col * cw
    y1 = pad + row * ch
    return x1, y1, x1 + cw, y1 + ch


def _wrap_text_px(draw, text: str, font, max_width: int, max_lines: int = 3) -> list[str]:
    """Ngắt dòng theo đúng độ rộng pixel thực tế để chữ tiếng Việt không bao giờ tràn khung."""
    words = (text or "").split()
    if not words:
        return []
    lines = []
    cur = words[0]
    for wd in words[1:]:
        cand = cur + " " + wd
        bw = draw.textbbox((0, 0), cand, font=font)[2]
        if bw <= max_width:
            cur = cand
        else:
            lines.append(cur)
            cur = wd
            if len(lines) >= max_lines:
                break
    if len(lines) < max_lines:
        lines.append(cur)
    return lines[:max_lines]


def _phu_chu_banner_tieng_viet(img_bytes: bytes, save_path: Path, qc_moi: dict, bo_khung: dict, fallback_rgb: list[tuple[int, int, int]] | None = None):
    """Dàn chữ tiêu đề & nút kêu gọi tiếng Việt chuẩn dấu lên ảnh nền AI theo đúng định dạng và bố cục 3x3."""
    from PIL import Image, ImageDraw

    im = Image.open(io.BytesIO(img_bytes)).convert("RGBA")
    w, h = im.size
    cr = qc_moi.get("creative") if isinstance(qc_moi.get("creative"), dict) else (qc_moi or {})
    brief = qc_moi.get("image_brief") or {}
    l3 = (bo_khung or {}).get("lop3") or {}
    pos = l3.get("vi_tri") or {}
    co_overlay = bool((l3.get("thanh_phan") or {}).get("overlay_text", True))
    dang = str(l3.get("dang") or "Ảnh đơn")
    is_video_wide = (dang == "Video") or (w > h * 1.35)

    c1, c2, c3 = _parse_hex_colors(brief, fallback_rgb)
    accent_bg = (250, 204, 21, 242) if sum(c1) > 480 else (c3[0], c3[1], c3[2], 242)
    accent_fg = (127, 29, 29) if sum(accent_bg[:3]) > 420 else (255, 255, 255)

    overlay_items = cr.get("text_in_image") or []
    if isinstance(overlay_items, str):
        overlay_items = [x.strip() for x in overlay_items.split("|") if x.strip()]
    overlay_items = [str(x).strip() for x in overlay_items if str(x).strip()]

    if not is_video_wide and (not co_overlay or not overlay_items):
        im.convert("RGB").save(save_path, format="PNG")
        return

    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)

    main_title = overlay_items[0].upper() if overlay_items else ""
    sub_pill = overlay_items[1].upper() if len(overlay_items) > 1 else ""

    if is_video_wide:
        # Giao diện khung ngang Video / Livestream: nhãn TRỰC TIẾP góc trên trái + thanh tiêu đề gọn ở đáy
        badge_h = max(34, h // 15)
        f_live = _load_vn_font(max(16, badge_h // 2), bold=True)
        live_txt = "TRỰC TIẾP · LIVE"
        lw = draw.textbbox((0, 0), live_txt, font=f_live)[2] + 28
        draw.rounded_rectangle([24, 22, 24 + lw, 22 + badge_h], radius=8, fill=(220, 38, 38, 245))
        draw.text((38, 22 + (badge_h - f_live.size) // 2 - 2), live_txt, fill=(255, 255, 255, 255), font=f_live)

        bar_h = max(68, int(h * 0.17))
        y_bar1 = h - bar_h - 18
        draw.rounded_rectangle([24, y_bar1, w - 24, h - 18], radius=12, fill=(15, 23, 42, 215))
        f_main = _load_vn_font(max(20, bar_h // 3), bold=True)
        raw_title = (
            main_title
            or str(cr.get("headline") or (qc_moi.get("meta") or {}).get("advertiser") or "PHÁT TRỰC TIẾP")
        ).upper()
        wrapped = _wrap_text_px(draw, raw_title, f_main, w - 80, max_lines=1)
        title_line = wrapped[0] if wrapped else raw_title[:45]
        tw_txt = draw.textbbox((0, 0), title_line, font=f_main)[2]
        draw.text(((w - tw_txt) // 2, y_bar1 + (bar_h - f_main.size) // 2 - 2), title_line, fill=(255, 255, 255, 255), font=f_main)
    else:
        f_head = _load_vn_font(max(28, w // 22), bold=True)
        f_pill = _load_vn_font(max(20, w // 32), bold=True)

        tb_pos = str(pos.get("text_block") or "Trên-Giữa").lower()
        if "dưới" in tb_pos or "bottom" in tb_pos:
            box_y1 = int(h * 0.68)
        elif "giữa" in tb_pos and "trên" not in tb_pos:
            box_y1 = int(h * 0.14)
        else:
            box_y1 = int(h * 0.05)

        card_x1, card_x2 = int(w * 0.07), int(w * 0.93)
        lines = _wrap_text_px(draw, main_title, f_head, (card_x2 - card_x1) - 40, max_lines=2)
        line_h = int(f_head.size * 1.28)
        card_h = max(1, len(lines)) * line_h + 28
        draw.rounded_rectangle(
            [card_x1, box_y1, card_x2, box_y1 + card_h],
            radius=18,
            fill=(255, 255, 255, 232),
            outline=accent_bg[:3],
            width=4,
        )
        cy = box_y1 + 14
        for ln in lines:
            bbox = draw.textbbox((0, 0), ln, font=f_head)
            tw = bbox[2] - bbox[0]
            tx = max(card_x1 + 16, (w - tw) // 2)
            draw.text((tx, cy), ln, fill=(153, 27, 27), font=f_head)
            cy += line_h

        if sub_pill:
            pill_y1 = min(h - 70, box_y1 + card_h + 12) if "dưới" not in tb_pos else max(24, box_y1 - 60)
            p_txt = sub_pill[:34]
            pb = draw.textbbox((0, 0), p_txt, font=f_pill)
            pw = min(int(w * 0.82), (pb[2] - pb[0]) + 48)
            px1 = (w - pw) // 2
            draw.rounded_rectangle(
                [px1, pill_y1, px1 + pw, pill_y1 + 46],
                radius=23,
                fill=accent_bg,
                outline=(255, 255, 255, 255),
                width=3,
            )
            tx = (w - (pb[2] - pb[0])) // 2
            draw.text((tx, pill_y1 + 10), p_txt, fill=accent_fg, font=f_pill)

    out_im = Image.alpha_composite(im, layer).convert("RGB")
    out_im.save(save_path, format="PNG")


def _tao_poster_do_hoa_pillow(save_path: Path, qc_moi: dict, bo_khung: dict, w: int, h: int, fallback_rgb: list[tuple[int, int, int]] | None = None):
    """Dựng poster đồ họa sắc nét không chồng lấn theo đúng tỷ lệ, bảng màu, kiểu bố cục và lưới 3x3 của mẫu gốc."""
    from PIL import Image, ImageDraw

    cr = qc_moi.get("creative") if isinstance(qc_moi.get("creative"), dict) else (qc_moi or {})
    meta_m = qc_moi.get("meta") if isinstance(qc_moi.get("meta"), dict) else {}
    brief = qc_moi.get("image_brief") or {}
    l1 = (bo_khung or {}).get("lop1") or {}
    l3 = (bo_khung or {}).get("lop3") or {}
    l4 = (bo_khung or {}).get("lop4") or {}
    pos = l3.get("vi_tri") or {}
    tp = l3.get("thanh_phan") or {}
    layout_type = str(l3.get("kieu_bo_cuc") or "Sản phẩm ở trung tâm")

    c_top, c_bot, c_acc = _parse_hex_colors(brief, fallback_rgb)
    # Đảm bảo màu nhấn luôn đủ nổi bật so với nền
    if sum(abs(c_acc[i] - c_top[i]) for i in range(3)) < 110:
        c_acc = (245, 158, 11) if sum(c_top) < 380 else (220, 38, 38)

    img = Image.new("RGB", (w, h), c_bot)
    draw = ImageDraw.Draw(img)

    for y in range(h):
        t = y / max(1, h - 1)
        r = int(c_top[0] * (1 - t) + c_bot[0] * t)
        g = int(c_top[1] * (1 - t) + c_bot[1] * t)
        b = int(c_top[2] * (1 - t) + c_bot[2] * t)
        draw.line([(0, y), (w, y)], fill=(r, g, b))

    # Khung viền trang trí + họa tiết hình học theo kiểu bố cục Lớp 3
    draw.rectangle([22, 22, w - 22, h - 22], outline=c_acc, width=3)
    if "Chia đôi" in layout_type or "lưới" in layout_type.lower():
        draw.line([(w // 2, 165), (w // 2, h - 120)], fill=c_acc, width=3)
        draw.line([(48, (165 + h - 120) // 2), (w - 48, (165 + h - 120) // 2)], fill=c_acc, width=3)

    f_logo = _load_vn_font(max(18, w // 42), bold=True)
    f_big = _load_vn_font(max(26, w // 24), bold=True)
    f_med = _load_vn_font(max(21, w // 32), bold=True)
    f_sub = _load_vn_font(max(17, w // 44), bold=False)

    # 1. Vùng Logo (góc trên, không bao giờ đè lên banner)
    cur_top_y = 44
    if tp.get("logo", True) and str(pos.get("logo") or "").lower() not in ("none", "không có"):
        brand_lbl = str(meta_m.get("advertiser") or cr.get("display_link") or "THƯƠNG HIỆU MỚI").upper()[:22]
        lb = draw.textbbox((0, 0), brand_lbl, font=f_logo)
        lw = min(w - 96, (lb[2] - lb[0]) + 36)
        logo_pos = str(pos.get("logo") or "Trên-Trái").lower()
        lx1 = (w - lw - 44) if ("phải" in logo_pos or "right" in logo_pos) else ((w - lw) // 2 if "giữa" in logo_pos else 44)
        draw.rounded_rectangle([lx1, cur_top_y, lx1 + lw, cur_top_y + 44], radius=12, fill=(255, 255, 255), outline=c_acc, width=2)
        draw.text((lx1 + 18, cur_top_y + 10), brand_lbl, fill=(15, 23, 42), font=f_logo)
        cur_top_y += 60

    # 2. Vùng Chữ đè ảnh (Banner) - chỉ vẽ nếu khung có overlay_text
    overlay_items = cr.get("text_in_image") or []
    if isinstance(overlay_items, str):
        overlay_items = [x.strip() for x in overlay_items.split("|") if x.strip()]
    co_overlay = bool(tp.get("overlay_text", bool(overlay_items)))
    tb_pos = str(pos.get("text_block") or "Trên-Giữa").lower()

    banner_box = None
    if co_overlay and overlay_items:
        main_ban = str(overlay_items[0]).upper()
        sub_ban = str(overlay_items[1]).upper() if len(overlay_items) > 1 else ""
        b_lines = _wrap_text_px(draw, main_ban, f_big, w - 130, max_lines=2)
        bh = len(b_lines) * int(f_big.size * 1.28) + (56 if sub_ban else 26)
        by1 = (h - bh - 44) if ("dưới" in tb_pos or "bottom" in tb_pos) else cur_top_y
        draw.rounded_rectangle([44, by1, w - 44, by1 + bh], radius=16, fill=c_acc)
        fg_ban = (255, 255, 255) if sum(c_acc) < 390 else (15, 23, 42)
        ty = by1 + 12
        for bl in b_lines:
            bw = draw.textbbox((0, 0), bl, font=f_big)[2]
            draw.text(((w - bw) // 2, ty), bl, fill=fg_ban, font=f_big)
            ty += int(f_big.size * 1.28)
        if sub_ban:
            sb_w = draw.textbbox((0, 0), sub_ban[:34], font=f_logo)[2]
            draw.text(((w - sb_w) // 2, ty + 4), sub_ban[:34], fill=fg_ban, font=f_logo)
        banner_box = (by1, by1 + bh)

    # 3. Thẻ trọng tâm sản phẩm / thông điệp (nằm gọn trong vùng trống còn lại, không chạm banner)
    safe_top = (banner_box[1] + 22) if (banner_box and banner_box[0] < h // 2) else (cur_top_y + 12)
    safe_bot = (banner_box[0] - 22) if (banner_box and banner_box[0] >= h // 2) else (h - 46)
    avail_h = max(180, safe_bot - safe_top)

    px1, py1, px2, py2 = _grid_box(pos.get("product") or "Giữa-Giữa", w, h)
    cx = (px1 + px2) // 2
    cy = safe_top + avail_h // 2
    rad = int(min(w * 0.34, avail_h * 0.44))
    draw.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], outline=c_acc, width=4)

    card_w = min(int(w * 0.80), w - 96)
    card_h = min(int(avail_h * 0.78), 260)
    card_x1 = max(48, min(w - card_w - 48, cx - card_w // 2))
    card_x2 = card_x1 + card_w
    card_y1 = max(safe_top, cy - card_h // 2)
    card_y2 = min(safe_bot, card_y1 + card_h)
    draw.rounded_rectangle([card_x1, card_y1, card_x2, card_y2], radius=22, fill=(255, 255, 255), outline=c_acc, width=4)

    chu_the = str(brief.get("chu_the") or cr.get("headline") or meta_m.get("advertiser") or "Phiên bản quảng cáo mới")
    offer_txt = str((qc_moi.get("noi_dung_offer") or {}).get("hua_gi") or cr.get("description") or "")
    meta_tag = f"{layout_type}"

    ty = card_y1 + 20
    draw.text((card_x1 + 24, ty), meta_tag[:46], fill=c_acc if sum(c_acc) < 420 else (37, 99, 235), font=f_sub)
    ty += int(f_sub.size * 1.45)

    for line in _wrap_text_px(draw, chu_the, f_med, card_w - 48, max_lines=2):
        draw.text((card_x1 + 24, ty), line, fill=(15, 23, 42), font=f_med)
        ty += int(f_med.size * 1.32)

    if offer_txt and ty + 32 < card_y2 - 48:
        ty += 6
        for line in _wrap_text_px(draw, offer_txt, f_sub, card_w - 48, max_lines=3):
            draw.text((card_x1 + 24, ty), line, fill=(71, 85, 105), font=f_sub)
            ty += int(f_sub.size * 1.3)

    if l4.get("co_offer") and ty + 36 < card_y2:
        badge_txt = "ƯU ĐÃI ĐẶC BIỆT"
        bb = draw.textbbox((0, 0), badge_txt, font=f_sub)
        bw = (bb[2] - bb[0]) + 34
        draw.rounded_rectangle([card_x1 + 24, card_y2 - 46, card_x1 + 24 + bw, card_y2 - 14], radius=16, fill=c_acc)
        fg_b = (255, 255, 255) if sum(c_acc) < 390 else (15, 23, 42)
        draw.text((card_x1 + 41, card_y2 - 40), badge_txt, fill=fg_b, font=f_sub)

    img.save(save_path, format="PNG")


def _tinh_cac_o_album(grid_layout: str, so_anh_con: int, w: int = 1000, h: int = 1000, gap: int = 8) -> list[tuple[int, int, int, int]]:
    """Tính tọa độ (x1, y1, x2, y2) từng ảnh con trên nền trắng có rãnh ngăn cách kiểu Facebook."""
    gl = (grid_layout or "").strip()
    if gl == "1_tren_3_duoi":
        ht = int((h - gap) * 0.55)
        hb = h - ht - gap
        wb = (w - 2 * gap) // 3
        return [
            (0, 0, w, ht),
            (0, ht + gap, wb, ht + gap + hb),
            (wb + gap, ht + gap, 2 * wb + gap, ht + gap + hb),
            (2 * (wb + gap), ht + gap, w, ht + gap + hb),
        ]
    if gl == "1_tren_2_duoi" or so_anh_con == 3:
        ht = (h - gap) // 2
        wb = (w - gap) // 2
        return [
            (0, 0, w, ht),
            (0, ht + gap, wb, h),
            (wb + gap, ht + gap, w, h),
        ]
    if gl == "1_trai_2_phai":
        wl = int(w * 0.56)
        hr = (h - gap) // 2
        return [
            (0, 0, wl, h),
            (wl + gap, 0, w, hr),
            (wl + gap, hr + gap, w, h),
        ]
    if gl == "1_hang_2_cot" or so_anh_con == 2:
        wt = (w - gap) // 2
        return [(0, 0, wt, h), (wt + gap, 0, w, h)]
    ht = (h - gap) // 2
    wt = (w - gap) // 2
    return [
        (0, 0, wt, ht),
        (wt + gap, 0, w, ht),
        (0, ht + gap, wt, h),
        (wt + gap, ht + gap, w, h),
    ]


def _dung_album_nhieu_anh(
    out_file: Path,
    ad_id: str,
    qc_moi: dict,
    bo_khung: dict,
    en_base_prompt: str,
    mode: str,
    fallback_rgb: list[tuple[int, int, int]] | None,
) -> str:
    """Sinh và ghép nhiều ảnh con tách biệt lên lưới Album nền trắng kiểu Facebook."""
    from concurrent.futures import ThreadPoolExecutor
    from PIL import Image, ImageDraw, ImageOps

    l3 = (bo_khung or {}).get("lop3") or {}
    so_anh = max(2, min(5, int(l3.get("so_anh_con") or 5)))
    grid_layout = str(l3.get("kieu_luoi_anh") or "2_tren_3_duoi")
    cr = qc_moi.get("creative") if isinstance(qc_moi.get("creative"), dict) else (qc_moi or {})
    brief = qc_moi.get("image_brief") or {}
    offer = qc_moi.get("noi_dung_offer") or {}

    W, H, gap = 1000, 1000, 8
    tiles = _tinh_cac_o_album(grid_layout, so_anh, W, H, gap)
    canvas = Image.new("RGB", (W, H), (255, 255, 255))

    overlay_items = cr.get("text_in_image") or []
    if isinstance(overlay_items, str):
        overlay_items = [x.strip() for x in overlay_items.split("|") if x.strip()]
    overlay_items = [str(x).strip() for x in overlay_items if str(x).strip()]

    chu_the = str(brief.get("chu_the") or cr.get("headline") or "Sản phẩm mới")
    tile_specs = [
        ("Hero Poster", overlay_items[0] if overlay_items else chu_the, overlay_items[1] if len(overlay_items) > 1 else (offer.get("hua_gi") or ""), "hero promotional poster, front view"),
        ("Bảng Ưu Đãi & Quyền Lợi", "ƯU ĐÃI & QUYỀN LỢI", str(offer.get("hua_gi") or cr.get("description") or ""), "clean infographic card layout, bright warm background"),
        ("Chi Tiết Phiên Bản 1", overlay_items[2] if len(overlay_items) > 2 else "PHIÊN BẢN TIÊU CHUẨN", str(cr.get("headline") or chu_the), "close-up product showcase, studio lighting"),
        ("Chi Tiết Phiên Bản 2", overlay_items[3] if len(overlay_items) > 3 else "TRẢI NGHIỆM THỰC TẾ", str(offer.get("dieu_kien") or "Chất lượng cam kết"), "lifestyle usage scene, vibrant colors"),
        ("Chi Tiết Phiên Bản 3", overlay_items[4] if len(overlay_items) > 4 else "ĐẶT LỊCH / ĐĂNG KÝ", str(cr.get("cta") or "Xem chi tiết"), "flatlay arrangement, clean composition"),
    ]

    c_top, c_bot, c_acc = _parse_hex_colors(brief, fallback_rgb)
    if sum(abs(c_acc[i] - c_top[i]) for i in range(3)) < 110:
        c_acc = (220, 38, 38) if sum(c_top) > 380 else (245, 158, 11)

    def _tao_mot_o(idx: int, rect: tuple[int, int, int, int]) -> tuple[int, Image.Image]:
        x1, y1, x2, y2 = rect
        tw, th = x2 - x1, y2 - y1
        role_lbl, title_txt, sub_txt, style_hint = tile_specs[idx % len(tile_specs)]
        tile_im = None

        if mode != "rule":
            try:
                p_tile = urllib.parse.quote(f"{en_base_prompt[:260]}, {style_hint}, no text, 4k")
                seed = abs(hash(f"{ad_id}_tile_{idx}")) % 99999
                u = f"https://image.pollinations.ai/prompt/{p_tile}?width={max(512, tw)}&height={max(512, th)}&seed={seed}&model=flux&nologo=true"
                req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=28) as resp:
                    raw_b = resp.read()
                    if "image" in resp.headers.get("Content-Type", "") and len(raw_b) > 4000:
                        tile_im = ImageOps.fit(Image.open(io.BytesIO(raw_b)).convert("RGB"), (tw, th))
            except Exception:
                tile_im = None

        if tile_im is None:
            tile_im = Image.new("RGB", (tw, th), c_bot)
            dr_bg = ImageDraw.Draw(tile_im)
            shift = idx * 14
            for yy in range(th):
                t = yy / max(1, th - 1)
                col = tuple(
                    max(15, min(250, int(c_top[c] * (1 - t) + c_bot[c] * t + (shift if c == 0 else -shift // 2))))
                    for c in range(3)
                )
                dr_bg.line([(0, yy), (tw, yy)], fill=col)
            dr_bg.rectangle([12, 12, tw - 12, th - 12], outline=c_acc, width=3)

        dr = ImageDraw.Draw(tile_im)
        f_t = _load_vn_font(max(18, tw // 19), bold=True)
        f_s = _load_vn_font(max(14, tw // 26), bold=False)

        pad = 16
        lines_t = _wrap_text_px(dr, title_txt.upper(), f_t, tw - 2 * pad - 20, max_lines=2)
        bh = len(lines_t) * int(f_t.size * 1.28) + 20
        dr.rounded_rectangle([pad, pad, tw - pad, pad + bh], radius=12, fill=(255, 255, 255))
        dr.rounded_rectangle([pad, pad, tw - pad, pad + bh], radius=12, outline=c_acc, width=3)
        ty = pad + 10
        for ln in lines_t:
            bw = dr.textbbox((0, 0), ln, font=f_t)[2]
            dr.text(((tw - bw) // 2, ty), ln, fill=(153, 27, 27), font=f_t)
            ty += int(f_t.size * 1.28)

        if sub_txt:
            lines_s = _wrap_text_px(dr, str(sub_txt), f_s, tw - 2 * pad - 24, max_lines=3)
            sh_box = len(lines_s) * int(f_s.size * 1.3) + 20
            sy1 = max(pad + bh + 12, th - pad - sh_box)
            dr.rounded_rectangle([pad, sy1, tw - pad, sy1 + sh_box], radius=12, fill=c_acc)
            fg_s = (15, 23, 42) if sum(c_acc) > 420 else (255, 255, 255)
            sy = sy1 + 10
            for ln in lines_s:
                sw_txt = dr.textbbox((0, 0), ln, font=f_s)[2]
                dr.text(((tw - sw_txt) // 2, sy), ln, fill=fg_s, font=f_s)
                sy += int(f_s.size * 1.3)

        return idx, tile_im

    with ThreadPoolExecutor(max_workers=len(tiles)) as ex:
        results = list(ex.map(lambda item: _tao_mot_o(item[0], item[1]), enumerate(tiles)))

    for idx, tile_im in results:
        x1, y1, _, _ = tiles[idx]
        canvas.paste(tile_im, (x1, y1))

    canvas.save(out_file, format="PNG")
    return f"Album lưới {len(tiles)} ảnh con ({grid_layout}) trên nền trắng kiểu Facebook"

def _tinh_kich_thuoc_chuan_tu_ty_le(l3: dict) -> tuple[int, int, str]:
    """Tính (gen_w, gen_h) bội số của 64 bám sát exact_ratio của vùng media gốc, không bao giờ cắt/méo khung."""
    kt_media = l3.get("kich_thuoc_media") or {}
    exact_ratio = float(kt_media.get("exact_ratio") or 0.0)
    ti_le = str(l3.get("ti_le_khung") or "")

    if exact_ratio <= 0.0:
        if "1.91:1" in ti_le or "ngang" in ti_le.lower():
            exact_ratio = 1.91
        elif "9:16" in ti_le:
            exact_ratio = 0.5625
        elif "1:1" in ti_le:
            exact_ratio = 1.0
        else:
            exact_ratio = 0.8

    r = max(0.45, min(2.2, exact_ratio))
    best_pair = (960, 960)
    best_err = 999.0
    for gw in range(640, 1408, 64):
        for gh in range(640, 1408, 64):
            area = gw * gh
            if not (680000 <= area <= 1150000):
                continue
            err = abs((gw / gh) - r)
            if err < best_err:
                best_err = err
                best_pair = (gw, gh)

    gw, gh = best_pair
    if gw > gh * 1.2:
        hint = "wide landscape edge-to-edge full-bleed composition, horizontal layout, no black bars, no borders"
    elif gh > gw * 1.2:
        hint = "vertical portrait edge-to-edge full-bleed composition, no black bars, no borders"
    else:
        hint = "square 1:1 edge-to-edge full-bleed composition, no black bars, no borders"
    return gw, gh, hint

def sinh_anh_quang_cao_moi(
    ad_id: str,
    out_dir: Path,
    qc_moi: dict,
    bo_khung: dict,
    prompt_anh: str,
    mode: str = "api",
    img_goc_path: Path | None = None,
) -> str:
    for old in out_dir.glob("anh_quang_cao_moi.*"):
        old.unlink(missing_ok=True)

    aspect_str, w, h = _lay_ti_le_khung(bo_khung)
    cr = qc_moi.get("creative") if isinstance(qc_moi.get("creative"), dict) else (qc_moi or {})
    brief = qc_moi.get("image_brief") or {}
    l3 = (bo_khung or {}).get("lop3") or {}
    overlay_list = cr.get("text_in_image") or []
    overlay_txt = " | ".join(str(x) for x in overlay_list) if isinstance(overlay_list, list) else str(overlay_list)

    media_ref_bytes, real_palette = _cat_vung_anh_media(img_goc_path)

    full_prompt = (
        f"Create a refreshed Vietnamese Facebook advertisement visual (aspect ratio {aspect_str}) that closely preserves "
        f"the visual style, color palette, background art direction, and 3x3 layout composition of the attached reference ad image.\n"
        f"Visual style: {l3.get('visual_style') or 'Commercial graphic poster'}\n"
        f"New visual direction: {prompt_anh.strip()}\n"
    )
    if brief:
        full_prompt += f"Visual brief: {json.dumps(brief, ensure_ascii=False)}\n"
    if overlay_txt:
        full_prompt += f"Render crisp, accurate Vietnamese promotional banner text on the image: {overlay_txt}\n"

    nap_env_neu_co(ROOT)
    api_key = lam_sach_api_key(os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "")

    # Nếu mẫu gốc là bài đăng Album nhiều ảnh con (ví dụ 2 trên - 3 dưới), dựng đúng lưới nhiều ảnh tách biệt
    so_anh_con = int(l3.get("so_anh_con") or 1)
    if so_anh_con > 1 or str(l3.get("dang") or "") == "Nhiều ảnh (Album)":
        chu_the_base = brief.get("chu_the") or "modern commercial product photography"
        en_album_prompt = f"Commercial Facebook ad photo tile, {chu_the_base}, bright clean studio aesthetic"
        out_file = out_dir / "anh_quang_cao_moi.png"
        return _dung_album_nhieu_anh(out_file, ad_id, qc_moi, bo_khung, en_album_prompt, mode, real_palette)

    # Nhánh 1: Gemini Multimodal Image Generation (gửi kèm vùng ảnh media gốc làm tham chiếu trực tiếp)
    if api_key and mode != "rule":
        req_parts = [{"text": full_prompt}]
        if media_ref_bytes:
            req_parts.append({
                "inlineData": {
                    "mimeType": "image/jpeg",
                    "data": base64.b64encode(media_ref_bytes).decode("ascii"),
                }
            })

        for img_model in ("gemini-2.5-flash-image", "gemini-2.0-flash-preview-image-generation"):
            try:
                url = tao_gemini_url(img_model, api_key)
                payload = {
                    "contents": [{"parts": req_parts}],
                    "generationConfig": {"responseModalities": ["TEXT", "IMAGE"]},
                }
                res = _http_post_json(url, payload, timeout=15)
                for cand in res.get("candidates") or []:
                    for part in (cand.get("content") or {}).get("parts") or []:
                        inline = part.get("inlineData") or part.get("inline_data")
                        if inline and inline.get("data"):
                            mime = inline.get("mimeType") or inline.get("mime_type") or "image/png"
                            ext = ".jpg" if ("jpeg" in mime or "jpg" in mime) else ".png"
                            out_file = out_dir / f"anh_quang_cao_moi{ext}"
                            out_file.write_bytes(base64.b64decode(inline["data"]))
                            return f"Ảnh AI từ {img_model} (tham chiếu trực tiếp ảnh gốc)"
            except Exception:
                pass

    # Nhánh 2: Dùng Gemini Vision phân tích phong cách ảnh gốc -> sinh nền qua Pollinations + dàn chữ banner tiếng Việt
    en_prompt = ""
    if api_key and mode != "rule":
        try:
            txt_model = os.environ.get("MO_HINH") or "gemini-2.5-flash"
            url_tr = tao_gemini_url(txt_model, api_key)
            vision_parts = [{
                "text": (
                    "Look at the attached reference Facebook ad image (if provided) and the new ad brief below. "
                    "Write a vivid English image-generation prompt (max 65 words, NO text/letters inside image) that "
                    "faithfully reproduces the EXACT graphic style (e.g. bright 2D/3D vector poster illustration vs studio photo), "
                    "the exact dominant background colors, lighting, and hero subject placement in the center, leaving clean "
                    "headroom at the top for Vietnamese banner typography:\n"
                    f"New subject/brief: {json.dumps(brief, ensure_ascii=False)} | {prompt_anh[:500]}"
                )
            }]
            if media_ref_bytes:
                vision_parts.append({
                    "inlineData": {
                        "mimeType": "image/jpeg",
                        "data": base64.b64encode(media_ref_bytes).decode("ascii"),
                    }
                })
            tr_payload = {
                "contents": [{"parts": vision_parts}],
                "generationConfig": {"temperature": 0.3, "maxOutputTokens": 130},
            }
            tr_res = _http_post_json(url_tr, tr_payload, timeout=25)
            parts = ((tr_res.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
            en_prompt = "".join(p.get("text", "") for p in parts).strip()
        except Exception:
            en_prompt = ""

    if not en_prompt:
        chu_the = brief.get("chu_the") or "sleek modern product in glowing gift box"
        boi_canh = brief.get("boi_canh") or "bright warm pastel yellow commercial vector poster illustration, vibrant festive lighting"
        en_prompt = f"Commercial Facebook ad poster art, {chu_the}, {boi_canh}, clean top space for headline, no text, 4k"

    if mode != "rule":
        for poll_model in ("flux", "turbo"):
            try:
                encoded = urllib.parse.quote(en_prompt[:420])
                seed = abs(hash(ad_id + poll_model + str(len(prompt_anh)))) % 99999
                poll_url = urllib.parse.urlunsplit((
                    "https",
                    "image.pollinations.ai",
                    f"/prompt/{encoded}",
                    f"width={w}&height={h}&seed={seed}&model={poll_model}&nologo=true",
                    "",
                ))
                req = urllib.request.Request(poll_url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=12) as resp:
                    ctype = resp.headers.get("Content-Type", "")
                    img_bytes = resp.read()
                    if "image" in ctype and len(img_bytes) > 4000:
                        out_file = out_dir / "anh_quang_cao_moi.png"
                        _phu_chu_banner_tieng_viet(img_bytes, out_file, qc_moi, bo_khung, fallback_rgb=real_palette)
                        return f"Ảnh AI ({poll_model} bám phong cách gốc) + Dàn chữ banner tiếng Việt"
            except Exception:
                pass

    # Nhánh 3: Poster đồ họa dựng bằng bảng màu thật trích từ ảnh gốc
    out_file = out_dir / "anh_quang_cao_moi.png"
    _tao_poster_do_hoa_pillow(out_file, qc_moi, bo_khung, w, h, fallback_rgb=real_palette)
    return "Ảnh Poster đồ họa dựng theo bảng màu & bố cục 4 lớp của mẫu gốc"


def badges(items, cls="tag") -> str:
    if not items:
        return '<span class="muted">Không có</span>'
    if isinstance(items, str):
        items = [items]
    return "".join(f'<span class="{cls}">{html.escape(str(x))}</span>' for x in items)


def fmt_field_val(val, empty_hint: str = "Trống (giữ đúng khung gốc)") -> str:
    if val is None or val == "" or val == []:
        return f'<span class="empty-pill">{html.escape(empty_hint)}</span>'
    if isinstance(val, list):
        return "".join(f'<span class="tag tag-amber">{html.escape(str(x))}</span>' for x in val)
    return html.escape(str(val))


def build_4_layers_cards(moxe_obj: dict, bo_khung: dict) -> str:
    if moxe_obj and ("layer1" in moxe_obj or "layer2" in moxe_obj):
        l1 = moxe_obj.get("layer1") or {}
        l2 = moxe_obj.get("layer2") or {}
        l3 = moxe_obj.get("layer3") or {}
        l4 = moxe_obj.get("layer4") or {}
        cr = moxe_obj.get("creative") or {}

        topic = l1.get("topic", "Không rõ")
        sents = l1.get("sentiments") or []
        strats1 = l1.get("strategies") or []
        symb = l1.get("symbolism") or []
        ar = l1.get("action_reason") or {}

        overall2 = l2.get("overall") or []
        by_f = l2.get("by_field") or {}
        f_details = []
        for fn, label in [("primary_text", "Primary"), ("headline", "Headline"), ("description", "Description"), ("image", "Ảnh")]:
            info = by_f.get(fn) or {}
            st = info.get("status", "")
            sts = info.get("strategies") or []
            if st == "labeled" and sts:
                f_details.append(f"<b>{label}:</b> {', '.join(sts)}")
            elif st == "not_visible":
                f_details.append(f"<b>{label}:</b> <i>Không hiển thị</i>")
            elif st == "duplicate":
                f_details.append(f"<b>{label}:</b> <i>Lặp ô khác</i>")
        ev2 = l2.get("evidence") or ""

        fmt = l3.get("format", "Ảnh đơn")
        so_con = int(l3.get("so_anh_con") or 1)
        luoi_con = l3.get("grid_layout") or ""
        if so_con > 1:
            fmt = f"{fmt} ({so_con} ảnh con · lưới {luoi_con})"
        ratio = l3.get("aspect_ratio", "Không rõ")
        layout = l3.get("layout_type", "Không rõ")
        vis_style = l3.get("visual_style") or ""
        palette = l3.get("color_palette") or []
        comp3 = l3.get("components") or {}
        pos = l3.get("positions") or {}
        focal = l3.get("focal_element") or ""
        tratio = l3.get("text_ratio", "Không rõ")
        tf = l3.get("text_fields") or {}
        p_info = tf.get("primary") or {}
        p_role = f"{p_info.get('role', '—')} ({p_info.get('length', '—')})"
        h_role = (tf.get("headline") or {}).get("role", "—")
        d_role = (tf.get("description") or {}).get("role", "—")
        cta_role = "Kêu gọi hành động" if cr.get("cta") else "Không thấy"
        dl_role = "Tên miền" if cr.get("display_link") else "Không thấy"

        has_off = l4.get("has_offer", False)
        ptypes = l4.get("promise_types") or []
        ptext = l4.get("promise_text") or "—"
        price_val = l4.get("price") or ""
        conds = l4.get("conditions") or []
        ctext = l4.get("conditions_text") or ""
        htg = l4.get("how_to_get") or {}
        chans = htg.get("channels") or []
        cta_l4 = htg.get("cta_text") or ""
        link_l4 = htg.get("link") or ""
        comp = l4.get("completeness", "—")
        ev4 = l4.get("evidence") or ""
    elif bo_khung:
        l1 = bo_khung.get("lop1") or {}
        l2 = bo_khung.get("lop2") or {}
        l3 = bo_khung.get("lop3") or {}
        l4 = bo_khung.get("lop4") or {}

        topic = l1.get("chu_de", "Từ bộ khung chuẩn")
        sents = l1.get("cam_xuc_nguoi_xem") or []
        strats1 = l1.get("thu_phap_hinh_anh") or []
        symb, ar = [], {}
        overall2 = l2.get("chien_luoc_tong_the") or []
        f_details, ev2 = [], ""

        fmt = l3.get("dang", "Ảnh đơn")
        ratio = l3.get("ti_le_khung", "Không rõ")
        layout = l3.get("kieu_bo_cuc", "Không rõ")
        vis_style = l3.get("phong_cach_do_hoa") or ""
        palette = l3.get("bang_mau") or []
        comp3 = l3.get("thanh_phan") or {}
        pos = l3.get("vi_tri") or {}
        focal = l3.get("diem_nhan_thi_giac") or ""
        tratio = l3.get("ti_le_chu_tren_anh", "Không rõ")
        oc = l3.get("o_chu") or {}
        p_role = (oc.get("primary_text") or {}).get("vai_tro", "—")
        h_role = (oc.get("headline") or {}).get("vai_tro", "—")
        d_role = (oc.get("description") or {}).get("vai_tro", "—")
        cta_role = (oc.get("cta") or {}).get("vai_tro", "—")
        dl_role = (oc.get("display_link") or {}).get("vai_tro", "—")

        has_off = l4.get("co_offer", False)
        ptypes = l4.get("loai_uu_dai") or []
        ptext, price_val, ctext, cta_l4, link_l4, ev4 = "—", "", "", "", "", ""
        conds = l4.get("loai_dieu_kien") or []
        chans = l4.get("kenh_nhan") or []
        comp = l4.get("du_3_phan", "—")
    else:
        return '<div class="empty-box">Chưa có dữ liệu mổ xẻ 4 lớp. Hãy chọn ảnh gốc và bấm <b>1. Đọc &amp; Mổ xẻ ảnh gốc</b>.</div>'

    palette_html = "".join(
        f'<span class="swatch-pill"><i class="swatch-dot" style="background:{html.escape(str(c))}"></i>{html.escape(str(c))}</span>'
        for c in palette[:4] if str(c).startswith("#")
    )
    comp_labels = [lbl for key, lbl in [("logo", "Logo"), ("product", "Sản phẩm"), ("human", "Người"), ("overlay_text", "Chữ đè ảnh")] if comp3.get(key)]
    ar_html = (
        f"<div><b>Kêu gọi &amp; Lý do:</b> <i>{html.escape(str(ar.get('action')))}</i> &rarr; {html.escape(str(ar.get('reason') or ''))}</div>"
        if ar.get("action")
        else ""
    )
    symb_html = f"<div><b>Biểu tượng:</b> {badges(symb, 'tag')}</div>" if symb else ""
    htg_extra = " · ".join(x for x in [f"CTA: <code>{html.escape(str(cta_l4))}</code>" if cta_l4 else "", f"Link: <code>{html.escape(str(link_l4))}</code>" if link_l4 else ""] if x)

    return f"""
    <div class="layers-stack">
      <div class="layer-card l1">
        <div class="layer-head"><span class="layer-num">Lớp 1</span> Nội dung &amp; Cảm xúc</div>
        <div class="layer-body">
          <div><b>Chủ đề:</b> <span class="tag tag-purple">{html.escape(str(topic))}</span></div>
          <div><b>Cảm xúc gợi ra:</b> {badges(sents, "tag tag-purple")}</div>
          <div><b>Thủ pháp hình ảnh:</b> {badges(strats1, "tag")}</div>
          {symb_html}
          {ar_html}
        </div>
      </div>

      <div class="layer-card l2">
        <div class="layer-head"><span class="layer-num">Lớp 2</span> Chiến thuật thuyết phục</div>
        <div class="layer-body">
          <div><b>Chiến thuật chủ đạo:</b> {badges(overall2, "tag tag-blue")}</div>
          {"<div class='sub-note'>" + " &nbsp;•&nbsp; ".join(f_details) + "</div>" if f_details else ""}
          {f"<div class='sub-note'><b>Bằng chứng:</b> {html.escape(str(ev2))}</div>" if ev2 else ""}
        </div>
      </div>

      <div class="layer-card l3">
        <div class="layer-head"><span class="layer-num">Lớp 3</span> Bố cục hình ảnh &amp; Vai trò 5 ô chữ</div>
        <div class="layer-body">
          <div><b>Khung &amp; Bố cục:</b> {html.escape(str(fmt))} · {html.escape(str(ratio))} · <b>{html.escape(str(layout))}</b></div>
          {f"<div><b>Phong cách đồ họa:</b> {html.escape(str(vis_style))}</div>" if vis_style else ""}
          {f"<div><b>Bảng màu:</b> {palette_html}</div>" if palette_html else ""}
          <div><b>Thành phần ảnh:</b> {badges(comp_labels, 'tag') if comp_labels else '<span class="muted">Không rõ</span>'} {f'· <b>Điểm nhấn:</b> {html.escape(str(focal))}' if focal else ''}</div>
          <div><b>Vị trí (3×3):</b> Logo: <code>{html.escape(str(pos.get('logo', 'Không có')))}</code> · Sản phẩm: <code>{html.escape(str(pos.get('product', 'Không có')))}</code> · Chữ trên ảnh: <code>{html.escape(str(pos.get('text_block', 'Không có')))}</code> (Tỉ lệ chữ: {html.escape(str(tratio))})</div>
          <div><b>Vai trò 5 ô chữ:</b> Primary: <i>{html.escape(str(p_role))}</i> · Headline: <i>{html.escape(str(h_role))}</i> · Description: <i>{html.escape(str(d_role))}</i> · CTA: <i>{html.escape(str(cta_role))}</i> · Link: <i>{html.escape(str(dl_role))}</i></div>
        </div>
      </div>

      <div class="layer-card l4">
        <div class="layer-head"><span class="layer-num">Lớp 4</span> Cơ chế Offer (Hứa gì · Điều kiện gì · Cách nhận)</div>
        <div class="layer-body">
          <div><b>Hứa gì (Ưu đãi):</b> {badges(ptypes, "tag tag-green") if has_off else '<span class="muted">Không có offer</span>'} {f'<span class="sub-note">({html.escape(str(ptext))})</span>' if ptext != '—' else ''} {f'<span class="tag tag-amber">Giá/Giá trị: {html.escape(str(price_val))}</span>' if price_val else ''}</div>
          <div><b>Điều kiện gì:</b> {badges(conds, "tag tag-amber")} {f'<span class="sub-note">({html.escape(str(ctext))})</span>' if ctext else ''}</div>
          <div><b>Nhận bằng cách nào:</b> {badges(chans, "tag tag-blue")} {f'({htg_extra})' if htg_extra else ''} &nbsp;|&nbsp; <b>Độ đầy đủ:</b> <span class="tag">{html.escape(str(comp))}</span></div>
          {f"<div class='sub-note'><b>Bằng chứng offer:</b> {html.escape(str(ev4))}</div>" if ev4 else ""}
        </div>
      </div>
    </div>
    """


HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Mổ xẻ &amp; Dựng lại Quảng cáo Facebook · Cấu trúc 4 Lớp</title>
  <style>
    :root {
      --bg: #f1f5f9;
      --surface: #ffffff;
      --border: #e2e8f0;
      --text: #0f172a;
      --muted: #64748b;
      --primary: #2563eb;
      --emerald: #059669;
      --amber: #d97706;
    }
    * { box-sizing: border-box; }
    body {
      font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
      background: var(--bg); color: var(--text); margin: 0; line-height: 1.5;
    }
    .topbar {
      background: linear-gradient(135deg, #0f172a 0%, #1e3a8a 100%);
      color: #fff; padding: 18px 28px; box-shadow: 0 2px 10px rgba(15, 23, 42, 0.12);
    }
    .topbar-inner {
      max-width: 1380px; margin: 0 auto; display: flex;
      justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 14px;
    }
    .brand h1 { margin: 0; font-size: 20px; font-weight: 700; letter-spacing: -0.01em; }
    .brand p { margin: 4px 0 0; font-size: 13px; color: #cbd5e1; }
    .sample-bar {
      display: flex; align-items: center; gap: 8px; background: rgba(255, 255, 255, 0.1);
      padding: 6px 10px; border-radius: 10px; border: 1px solid rgba(255, 255, 255, 0.18);
    }
    .sample-bar label { margin: 0; font-size: 12px; color: #e2e8f0; white-space: nowrap; }
    .sample-bar select {
      background: #fff; color: #0f172a; border: none; border-radius: 6px;
      padding: 6px 10px; font-size: 13px; font-weight: 600; min-width: 140px;
    }
    .sample-bar button {
      background: #38bdf8; color: #0f172a; border: none; border-radius: 6px;
      padding: 6px 12px; font-size: 13px; font-weight: 700; cursor: pointer;
    }
    .sample-bar button:hover { background: #7dd3fc; }

    .container { max-width: 1380px; margin: 22px auto; padding: 0 20px 40px; }
    .alert {
      background: #ecfdf5; border: 1px solid #6ee7b7; color: #065f46;
      padding: 12px 16px; border-radius: 10px; margin-bottom: 18px;
      font-size: 14px; font-weight: 500; white-space: pre-wrap;
    }
    .alert-err { background: #fef2f2; border-color: #fca5a5; color: #991b1b; }

    .control-card {
      background: var(--surface); border: 1px solid var(--border); border-radius: 14px;
      padding: 20px 22px; margin-bottom: 22px; box-shadow: 0 1px 3px rgba(15, 23, 42, 0.05);
    }
    .control-grid { display: grid; grid-template-columns: 1fr 1.35fr; gap: 22px; }
    @media (max-width: 960px) { .control-grid { grid-template-columns: 1fr; } }
    .step-box { background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 10px; padding: 14px 16px; }
    .step-badge {
      display: inline-block; font-size: 11px; font-weight: 700; text-transform: uppercase;
      letter-spacing: 0.04em; padding: 3px 8px; border-radius: 999px; margin-bottom: 8px;
    }
    .sb-blue { background: #dbeafe; color: #1e40af; }
    .sb-green { background: #d1fae5; color: #065f46; }

    .row-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
    label.field-lbl { display: block; font-size: 12.5px; font-weight: 600; color: #334155; margin: 8px 0 4px; }
    input[type="text"], select, textarea {
      width: 100%; padding: 9px 11px; border: 1px solid #cbd5e1; border-radius: 8px;
      font-size: 13.5px; color: var(--text); background: #fff; font-family: inherit;
    }
    input[type="text"]:focus, select:focus, textarea:focus {
      outline: none; border-color: var(--primary); box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.12);
    }
    .file-drop {
      border: 1.5px dashed #94a3b8; border-radius: 8px; padding: 10px 12px;
      background: #fff; margin-top: 4px; display: block; cursor: pointer;
    }
    .file-drop:hover { border-color: var(--primary); background: #eff6ff; }
    .chips { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }
    .chip {
      background: #e2e8f0; color: #1e293b; border: none; border-radius: 999px;
      padding: 4px 10px; font-size: 12px; font-weight: 500; cursor: pointer;
    }
    .chip:hover { background: #cbd5e1; }

    .actions-bar {
      display: flex; align-items: center; justify-content: space-between;
      flex-wrap: wrap; gap: 12px; margin-top: 16px; padding-top: 14px; border-top: 1px solid #e2e8f0;
    }
    .btn-group { display: flex; flex-wrap: wrap; gap: 10px; }
    .btn {
      border: none; border-radius: 8px; padding: 10px 16px; font-size: 13.5px;
      font-weight: 600; color: #fff; cursor: pointer;
    }
    .btn:hover { opacity: 0.93; }
    .btn:disabled { opacity: 0.55; cursor: wait; }
    .btn-blue { background: var(--primary); }
    .btn-amber { background: var(--amber); }
    .btn-emerald { background: var(--emerald); }

    .workspace { display: grid; grid-template-columns: 1fr 1fr; gap: 22px; align-items: start; }
    @media (max-width: 1050px) { .workspace { grid-template-columns: 1fr; } }
    .panel {
      background: var(--surface); border: 1px solid var(--border); border-radius: 14px;
      padding: 20px; box-shadow: 0 1px 3px rgba(15, 23, 42, 0.05);
    }
    .panel-blue { border-top: 4px solid var(--primary); }
    .panel-green { border-top: 4px solid var(--emerald); }
    .panel-title {
      display: flex; justify-content: space-between; align-items: center;
      margin: 0 0 14px; padding-bottom: 10px; border-bottom: 1px solid #f1f5f9;
    }
    .panel-title h2 { margin: 0; font-size: 16px; font-weight: 700; }
    .id-pill {
      background: #f1f5f9; color: #334155; font-family: Consolas, monospace;
      font-size: 12px; font-weight: 700; padding: 3px 9px; border-radius: 6px; border: 1px solid #cbd5e1;
    }

    .section-lbl {
      font-size: 12.5px; font-weight: 700; text-transform: uppercase;
      letter-spacing: 0.03em; color: #475569; margin: 16px 0 8px;
    }
    .img-frame {
      background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 10px;
      padding: 12px; text-align: center;
    }
    .img-frame img {
      max-width: 100%; max-height: 360px; border-radius: 8px; box-shadow: 0 2px 6px rgba(0, 0, 0, 0.08);
    }

    table.kv-table {
      width: 100%; border-collapse: collapse; font-size: 13px;
      border: 1px solid #e2e8f0; border-radius: 8px; overflow: hidden;
    }
    table.kv-table th, table.kv-table td {
      padding: 8px 10px; border-bottom: 1px solid #e2e8f0; text-align: left; vertical-align: top;
    }
    table.kv-table th { background: #f8fafc; color: #475569; font-weight: 600; width: 165px; }
    table.kv-table tr:last-child td, table.kv-table tr:last-child th { border-bottom: none; }

    .layers-stack { display: flex; flex-direction: column; gap: 10px; }
    .layer-card { border: 1px solid #e2e8f0; border-radius: 10px; padding: 11px 14px; background: #fff; }
    .layer-card.l1 { border-left: 4px solid #8b5cf6; background: #faf5ff; }
    .layer-card.l2 { border-left: 4px solid #2563eb; background: #eff6ff; }
    .layer-card.l3 { border-left: 4px solid #0284c7; background: #f0f9ff; }
    .layer-card.l4 { border-left: 4px solid #059669; background: #ecfdf5; }
    .layer-head { font-weight: 700; font-size: 13.5px; margin-bottom: 6px; color: #0f172a; }
    .layer-num {
      display: inline-block; background: #0f172a; color: #fff; font-size: 11px;
      padding: 1px 7px; border-radius: 5px; margin-right: 6px;
    }
    .layer-body { font-size: 13px; display: flex; flex-direction: column; gap: 5px; }
    .sub-note { font-size: 12px; color: #475569; }

    .tag {
      display: inline-block; background: #e2e8f0; color: #1e293b; font-size: 12px;
      font-weight: 600; padding: 2px 8px; border-radius: 6px; margin: 1px 4px 1px 0;
    }
    .tag-purple { background: #ede9fe; color: #5b21b6; }
    .tag-blue { background: #dbeafe; color: #1e40af; }
    .tag-green { background: #d1fae5; color: #065f46; }
    .tag-amber { background: #fef3c7; color: #92400e; }
    .empty-pill {
      display: inline-block; background: #f1f5f9; color: #64748b; font-size: 12px;
      font-style: italic; padding: 2px 8px; border-radius: 6px;
    }

    .fb-card {
      border: 1px solid #cbd5e1; border-radius: 12px; background: #fff;
      overflow: hidden; box-shadow: 0 3px 12px rgba(15, 23, 42, 0.08);
    }
    .fb-header { display: flex; align-items: center; gap: 10px; padding: 12px 14px 8px; }
    .fb-avatar {
      width: 38px; height: 38px; border-radius: 50%;
      background: linear-gradient(135deg, #059669, #2563eb); color: #fff;
      font-weight: 700; font-size: 13px; display: flex; align-items: center; justify-content: center;
    }
    .fb-page { font-weight: 700; font-size: 14px; color: #0f172a; }
    .fb-sponsored { font-size: 12px; color: #64748b; }
    .fb-primary { padding: 4px 14px 12px; font-size: 14px; color: #1e293b; white-space: pre-wrap; }
    .fb-media {
      background: #0f172a; border-top: 1px solid #e2e8f0; border-bottom: 1px solid #e2e8f0;
      text-align: center;
    }
    .fb-media img { display: block; max-width: 100%; max-height: 440px; margin: 0 auto; }
    .fb-media-bar {
      background: #f8fafc; padding: 6px 12px; display: flex; justify-content: space-between;
      align-items: center; font-size: 12px; color: #475569; border-top: 1px solid #e2e8f0;
    }
    .dl-link {
      background: #2563eb; color: #fff; text-decoration: none; padding: 4px 10px;
      border-radius: 6px; font-weight: 600; font-size: 12px;
    }
    .dl-link:hover { opacity: 0.9; }
    .fb-footer {
      background: #f1f5f9; padding: 10px 14px; display: flex;
      justify-content: space-between; align-items: center; gap: 12px;
    }
    .fb-link { font-size: 11px; text-transform: uppercase; color: #64748b; font-weight: 600; }
    .fb-headline { font-size: 14.5px; font-weight: 700; color: #0f172a; margin: 2px 0; }
    .fb-desc { font-size: 12.5px; color: #475569; }
    .fb-cta {
      background: #e2e8f0; color: #0f172a; font-weight: 700; font-size: 13px;
      padding: 8px 14px; border-radius: 6px; white-space: nowrap; border: 1px solid #cbd5e1;
    }

    .svg-wrap {
      background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 10px;
      padding: 10px; text-align: center;
    }
    .svg-wrap svg { max-width: 100%; height: auto; border-radius: 6px; }

    .prompt-box {
      position: relative; background: #0f172a; color: #f8fafc; border-radius: 10px;
      padding: 12px 14px; font-family: Consolas, monospace; font-size: 12.5px;
      white-space: pre-wrap; line-height: 1.5;
    }
    .copy-btn {
      background: #334155; color: #f8fafc; border: 1px solid #475569; border-radius: 6px;
      padding: 4px 10px; font-size: 12px; cursor: pointer; float: right; margin-left: 10px;
    }
    .copy-btn:hover { background: #475569; }

    .kpi-strip { display: grid; grid-template-columns: repeat(5, 1fr); gap: 8px; margin-top: 6px; }
    .kpi-item {
      background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px;
      padding: 8px 6px; text-align: center;
    }
    .kpi-item .v { font-size: 16px; font-weight: 800; color: #059669; }
    .kpi-item .k { font-size: 11px; color: #475569; }
    .swatch-pill {
      display: inline-flex; align-items: center; gap: 5px; background: #fff; border: 1px solid #cbd5e1;
      border-radius: 6px; padding: 2px 7px; font-size: 11.5px; font-family: Consolas, monospace; margin-right: 5px;
    }
    .swatch-dot { width: 11px; height: 11px; border-radius: 50%; border: 1px solid rgba(0,0,0,0.2); display: inline-block; }
    .chk-row { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }
    .chk-badge {
      display: inline-block; font-size: 12px; font-weight: 600; padding: 4px 10px; border-radius: 8px;
      background: #ecfdf5; color: #065f46; border: 1px solid #6ee7b7;
    }
    .chk-badge.warn { background: #fef3c7; color: #92400e; border-color: #fcd34d; }
    .vk-detail {
      margin-top: 10px; padding: 10px 12px; background: #f8fafc; border: 1px solid #e2e8f0;
      border-radius: 8px; font-size: 12.5px; display: flex; flex-direction: column; gap: 5px;
    }

    details.raw-toggle {
      margin-top: 14px; border: 1px solid #e2e8f0; border-radius: 8px;
      padding: 8px 12px; background: #f8fafc;
    }
    details.raw-toggle summary { cursor: pointer; font-size: 12.5px; font-weight: 600; color: #475569; }
    pre.code {
      background: #fff; border: 1px solid #e2e8f0; border-radius: 6px; padding: 10px;
      font-size: 12px; max-height: 280px; overflow: auto; white-space: pre-wrap; margin: 8px 0 0;
    }
    .muted { color: var(--muted); font-size: 13px; }
    .empty-box {
      padding: 18px; border: 1px dashed #cbd5e1; border-radius: 10px;
      text-align: center; color: #64748b; font-size: 13.5px; background: #f8fafc;
    }
  </style>
</head>
<body>
  <header class="topbar">
    <div class="topbar-inner">
      <div class="brand">
        <h1>Công cụ Mổ xẻ &amp; Dựng lại Quảng cáo Facebook</h1>
        <p>Phân tích cấu trúc 4 lớp (Ảnh + 5 ô chữ Facebook) &rarr; Sinh mẫu quảng cáo mới hoàn chỉnh (Ảnh mới + 5 ô chữ mới)</p>
      </div>
      <form class="sample-bar" method="GET" action="/">
        <label for="sample_select">Xem mẫu có sẵn:</label>
        <select id="sample_select" name="id">__OPTIONS_HTML__</select>
        <button type="submit">Mở mẫu</button>
      </form>
    </div>
  </header>

  <main class="container">
    __ALERT_HTML__

    <section class="control-card">
      <form id="pipeline_form" method="POST" action="/run_pipeline">
        <div class="control-grid">
          <div class="step-box">
            <span class="step-badge sb-blue">Bước 1 · Quảng cáo gốc đầu vào</span>
            <div class="row-2">
              <div>
                <label class="field-lbl" for="ad_id_input">Mã quảng cáo (ID):</label>
                <input type="text" id="ad_id_input" name="id" value="__SELECTED_ID__" required />
              </div>
              <div>
                <label class="field-lbl" for="mode_select">Chế độ xử lý:</label>
                <select id="mode_select" name="mode" onchange="capNhatGoiYMode()">
                  <option value="api" __SEL_API__>api (Chính thức — AI đọc ảnh + dựng lại ảnh &amp; 5 ô chữ mới)</option>
                  <option value="rule" __SEL_RULE__>rule (Offline — EasyOCR tiếng Việt đa vùng, lưới 3×3 không cần API Key)</option>
                </select>
                <div id="mode_hint" class="muted" style="font-size:11.5px; margin-top:4px; color:#475569;">Chế độ <b>api</b> dùng AI đọc ảnh gốc và sinh ảnh + 5 ô chữ mới (cần thiết lập <code>GEMINI_API_KEY</code>).</div>
              </div>
            </div>

            <label class="field-lbl">Tải ảnh chụp trọn bài quảng cáo Facebook gốc (gồm ảnh + 5 ô chữ):</label>
            <label for="anh_file_picker" id="drop_zone" class="file-drop">
              <div style="display:flex; align-items:center; justify-content:space-between; gap:10px; flex-wrap:wrap;">
                <span style="background:#2563eb; color:#fff; padding:6px 12px; border-radius:6px; font-size:13px; font-weight:600;">+ Chọn ảnh từ máy</span>
                <span class="muted" style="font-size:12.5px;">hoặc kéo thả file ảnh vào khung này</span>
              </div>
              <input type="file" id="anh_file_picker" accept="image/*" style="display:none;" />
              <input type="hidden" name="anh_ten_file" id="anh_ten_file" />
              <input type="hidden" name="anh_base64" id="anh_base64" />
              <div id="anh_status" class="muted" style="margin-top:8px; font-weight:600; color:#0f766e;">__IMG_STATUS__</div>
              <div id="local_preview_wrap" style="display:none; margin-top:8px;">
                <img id="local_preview_img" style="max-height:150px; border-radius:6px; border:1px solid #cbd5e1;" />
              </div>
            </label>
          </div>

          <div class="step-box">
            <span class="step-badge sb-green">Bước 2 · Sản phẩm / Thông điệp mới (Tùy chọn)</span>
            <label class="field-lbl" for="san_pham_input">Để trống nếu muốn giữ sản phẩm gốc (tạo hình ảnh &amp; câu chữ mới 100%), hoặc nhập sản phẩm khác để áp bộ khung sang ngành hàng mới:</label>
            <textarea id="san_pham_input" name="san_pham" rows="3" placeholder="Để trống = giữ nguyên sản phẩm/ưu đãi của ảnh gốc và tạo hình ảnh + câu chữ mới hoàn toàn..."></textarea>
            <div class="chips">
              <span class="muted" style="font-size:12px; align-self:center;">Hoặc chọn mẫu thử:</span>
              <button type="button" class="chip" onclick="fillSample('')">Giữ sản phẩm gốc</button>
              <button type="button" class="chip" onclick="fillSample('Trà sữa Mộc, mua 1 tặng 1 vào thứ 3 và thứ 4 hàng tuần khi mua size L, hotline 1900 8899, website trasuamoc.vn')">Trà sữa Mộc</button>
              <button type="button" class="chip" onclick="fillSample('Nha khoa Tâm An, miễn phí khám tổng quát và giảm 30% bọc răng sứ trong tháng này, đặt lịch qua hotline 0909 123 456, website nhakhoataman.vn')">Nha khoa Tâm An</button>
            </div>
          </div>
        </div>

        <div class="actions-bar">
          <div class="btn-group">
            <input type="hidden" name="step_action" id="step_action" value="both" />
            <button class="btn btn-blue submit-btn" type="submit" onclick="document.getElementById('step_action').value='moxe'">1. Đọc &amp; Mổ xẻ ảnh gốc (4 lớp)</button>
            <button class="btn btn-amber submit-btn" type="submit" onclick="document.getElementById('step_action').value='dunglai'">2. Dựng lại mẫu mới (Ảnh + 5 ô chữ)</button>
            <button class="btn btn-emerald submit-btn" type="submit" onclick="document.getElementById('step_action').value='both'">Chạy trọn quy trình (Bước 1 &rarr; Bước 2)</button>
          </div>
          <div id="loading_hint" class="muted" style="font-weight:600; color:#2563eb; display:none;">
            Đang phân tích cấu trúc &amp; sinh hình ảnh quảng cáo mới, vui lòng đợi trong giây lát...
          </div>
        </div>
      </form>
    </section>

    <section class="workspace">
      <div class="panel panel-blue">
        <div class="panel-title">
          <h2>1. Kết quả Mổ xẻ Quảng cáo Gốc</h2>
          <span class="id-pill">__SELECTED_ID__</span>
        </div>

        <div class="section-lbl" style="margin-top:0;">Ảnh quảng cáo gốc đầu vào</div>
        <div class="img-frame">__IMG_PREVIEW_HTML__</div>

        <div class="section-lbl">5 Ô chữ Facebook &amp; Chữ trên ảnh (Trích xuất từ mẫu gốc)</div>
        <table class="kv-table">
          <tbody>__GOC_TEXT_ROWS__</tbody>
        </table>

        <div class="section-lbl">Cấu trúc 4 Lớp đã mổ xẻ</div>
        __FOUR_LAYERS_HTML__

        <details class="raw-toggle">
          <summary>Xem dữ liệu JSON mổ xẻ 4 lớp chi tiết</summary>
          <pre class="code">__RAW_MEXE_JSON__</pre>
        </details>
      </div>

      <div class="panel panel-green">
        <div class="panel-title">
          <h2>2. Mẫu Quảng cáo Mới (Giữ nguyên bộ khung)</h2>
          <span class="id-pill">__SELECTED_ID__ · MỚI</span>
        </div>

        <div class="section-lbl" style="margin-top:0;">Bài quảng cáo Facebook mới hoàn chỉnh (Ảnh mới + 5 ô chữ mới)</div>
        __FB_MOCKUP_HTML__

        <div class="section-lbl">5 Ô chữ Facebook &amp; Chữ đè ảnh MỚI sinh</div>
        <table class="kv-table">
          <tbody>__MOI_TEXT_ROWS__</tbody>
        </table>

        <div class="section-lbl">Kiểm chứng giữ cấu trúc (Đối chiếu ngược 4 lớp)</div>
        __VK_HTML__

        <details class="raw-toggle">
          <summary>Xem Bố cục Wireframe (Lớp 3) &amp; Prompt sinh ảnh chi tiết</summary>
          <div style="margin-top:10px;">
            <div class="svg-wrap">__SVG_HTML__</div>
            <div class="prompt-box" style="margin-top:10px;"><button type="button" class="copy-btn" onclick="copyPrompt()">Sao chép Prompt</button><span id="prompt_text_content">__PROMPT_ANH__</span></div>
          </div>
        </details>

        <details class="raw-toggle">
          <summary>Xem bộ khung 4 lớp rút gọn (đã xóa sạch nội dung gốc)</summary>
          <pre class="code">__RAW_BOKHUNG_JSON__</pre>
        </details>
      </div>
    </section>
  </main>

  <script>
    function fillSample(text) {
      document.getElementById('san_pham_input').value = text;
    }

    function copyPrompt() {
      const txt = document.getElementById('prompt_text_content').innerText;
      navigator.clipboard.writeText(txt).then(() => {
        const btn = document.querySelector('.copy-btn');
        btn.textContent = 'Đã sao chép!';
        setTimeout(() => btn.textContent = 'Sao chép Prompt', 1800);
      });
    }

    const filePicker = document.getElementById('anh_file_picker');
    const dropZone = document.getElementById('drop_zone');

    function xuLyFileAnh(f) {
      const st = document.getElementById('anh_status');
      const btns = document.querySelectorAll('.submit-btn');
      const prevWrap = document.getElementById('local_preview_wrap');
      const prevImg = document.getElementById('local_preview_img');
      if (!f) {
        document.getElementById('anh_ten_file').value = '';
        document.getElementById('anh_base64').value = '';
        prevWrap.style.display = 'none';
        return;
      }
      document.getElementById('anh_ten_file').value = f.name;
      btns.forEach(b => b.disabled = true);
      st.textContent = 'Đang nạp ảnh gốc: ' + f.name + '...';
      const reader = new FileReader();
      reader.onload = function (ev) {
        const res = String(ev.target.result || '');
        const idx = res.indexOf(',');
        document.getElementById('anh_base64').value = idx >= 0 ? res.slice(idx + 1) : res;
        prevImg.src = res;
        prevWrap.style.display = 'block';
        btns.forEach(b => b.disabled = false);
        st.textContent = 'Đã nạp ảnh: ' + f.name + ' (Sẵn sàng mổ xẻ 4 lớp)';
      };
      reader.readAsDataURL(f);
    }

    if (dropZone) {
      dropZone.addEventListener('dragover', function (e) {
        e.preventDefault();
        dropZone.style.borderColor = '#2563eb';
        dropZone.style.background = '#eff6ff';
      });
      dropZone.addEventListener('dragleave', function () {
        dropZone.style.borderColor = '#94a3b8';
        dropZone.style.background = '#fff';
      });
      dropZone.addEventListener('drop', function (e) {
        e.preventDefault();
        dropZone.style.borderColor = '#94a3b8';
        dropZone.style.background = '#fff';
        const f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
        if (f) xuLyFileAnh(f);
      });
    }

    function capNhatGoiYMode() {
      const ms = document.getElementById('mode_select');
      const mh = document.getElementById('mode_hint');
      if (!ms || !mh) return;
      if (ms.value === 'rule') {
        mh.innerHTML = '<span style="color:#b45309; font-weight:600;">Lưu ý:</span> Chế độ <b>rule</b> phân tích trực tiếp hình học, bố cục lưới 3×3, sắc thái màu, thanh CTA và EasyOCR tiếng Việt đa vùng offline từ ảnh mà không cần API Key.';
      } else {
        mh.innerHTML = 'Chế độ <b>api</b> dùng AI đọc ảnh gốc và sinh ảnh + 5 ô chữ mới (cần thiết lập <code>GEMINI_API_KEY</code>).';
      }
    }
    capNhatGoiYMode();

    if (filePicker) {
      filePicker.addEventListener('change', function () {
        const f = this.files && this.files[0];
        xuLyFileAnh(f);
      });
    }

    const form = document.getElementById('pipeline_form');
    if (form) {
      form.addEventListener('submit', function () {
        document.getElementById('loading_hint').style.display = 'block';
        setTimeout(() => {
          document.querySelectorAll('.submit-btn').forEach(b => b.disabled = true);
        }, 20);
      });
    }
  </script>
</body>
</html>
"""


def render_trang_chu(
    selected_id: str = "QC_TEST",
    thong_bao: str = "",
    la_loi: bool = False,
    selected_mode: str | None = None,
) -> str:
    ids = danh_sach_id_co_san()
    input_id = selected_id
    if selected_id not in ids and not la_loi and ids:
        selected_id = ids[0]
        input_id = selected_id

    thu_muc_id = ROOT / "dung_lai" / selected_id
    bo_khung = doc_json(thu_muc_id / "bo_khung.json", default={})
    qc_moi = doc_json(thu_muc_id / "quang_cao_moi.json", default={})
    bao_cao_kt = doc_json(thu_muc_id / "bao_cao_kiem_tra.json", default={})
    bao_cao_vk = doc_json(thu_muc_id / "bao_cao_vong_kin_4_lop.json", default={})

    raw_moxe = doc_json(thu_muc_id / "khung_mo_xe_goc.json", default=None)
    moxe_obj = raw_moxe[0] if isinstance(raw_moxe, list) and raw_moxe else (raw_moxe if isinstance(raw_moxe, dict) else {})
    if not moxe_obj:
        moxe_obj = tim_mau_trong_du_lieu_chuan(selected_id)

    if selected_mode is None:
        che_do_luu = (moxe_obj.get("meta") or {}).get("che_do") or qc_moi.get("che_do") or ""
        selected_mode = "rule" if "rule" in str(che_do_luu).lower() else "api"

    if qc_moi and bo_khung and not bao_cao_vk:
        bao_cao_vk = phan_tich_nguoc_4_lop(qc_moi, bo_khung, mode=selected_mode)
        ghi_json(thu_muc_id / "bao_cao_vong_kin_4_lop.json", bao_cao_vk)

    svg_text = ""
    svg_file = thu_muc_id / "khung_bo_cuc.svg"
    if svg_file.exists():
        svg_text = svg_file.read_text(encoding="utf-8", errors="replace")

    prompt_anh = ""
    pa_file = thu_muc_id / "prompt_anh.txt"
    if pa_file.exists():
        prompt_anh = pa_file.read_text(encoding="utf-8", errors="replace")

    options_html = "".join(
        f'<option value="{html.escape(i)}" {"selected" if i == selected_id else ""}>{html.escape(i)}</option>'
        for i in ids
    )

    alert_cls = "alert alert-err" if la_loi else "alert"
    alert_html = f'<div class="{alert_cls}">{html.escape(thong_bao)}</div>' if thong_bao else ""

    img_goc_path = tim_anh_goc_cua_id(selected_id, moxe_obj)
    if img_goc_path:
        ext = img_goc_path.suffix.lower()
        mime = "image/png" if ext == ".png" else ("image/webp" if ext == ".webp" else "image/jpeg")
        b64_img = base64.b64encode(img_goc_path.read_bytes()).decode("ascii")
        img_preview_html = (
            f'<img src="data:{mime};base64,{b64_img}" alt="Ảnh quảng cáo gốc" />'
            f'<div class="muted" style="margin-top:6px; font-size:12px;">Tệp ảnh: <code>{html.escape(img_goc_path.name)}</code></div>'
        )
        img_status = f"Đang lưu ảnh gốc: {img_goc_path.name}"
    else:
        img_preview_html = '<div class="muted">Mẫu này lấy từ dữ liệu chuẩn văn bản hoặc chưa tải ảnh lên.</div>'
        img_status = "Bấm vào khung này hoặc kéo thả ảnh từ máy tính"

    goc_text_rows = ""
    if moxe_obj:
        cr_goc = moxe_obj.get("creative") or {}
        meta_goc = moxe_obj.get("meta") or {}
        goc_pairs = [
            ("Trang quảng cáo", meta_goc.get("advertiser")),
            ("primary_text", cr_goc.get("primary_text")),
            ("headline", cr_goc.get("headline")),
            ("description", cr_goc.get("description")),
            ("cta (Nút kêu gọi)", cr_goc.get("cta")),
            ("display_link", cr_goc.get("display_link")),
            ("text_in_image", cr_goc.get("text_in_image")),
        ]
        for k, v in goc_pairs:
            goc_text_rows += f"<tr><th>{html.escape(k)}</th><td>{fmt_field_val(v, 'Không có trong mẫu gốc')}</td></tr>"
    else:
        goc_text_rows = "<tr><td colspan='2' class='muted'>Chưa có dữ liệu 5 ô chữ gốc.</td></tr>"

    four_layers_html = build_4_layers_cards(moxe_obj, bo_khung)
    raw_moxe_json = json.dumps(moxe_obj or bo_khung or {}, ensure_ascii=False, indent=2)

    cr_moi = (qc_moi.get("creative") if isinstance(qc_moi.get("creative"), dict) else qc_moi) if qc_moi else {}
    meta_moi = (qc_moi.get("meta") if isinstance(qc_moi.get("meta"), dict) else {}) if qc_moi else {}
    moi_text_rows = ""
    if cr_moi:
        for k, lbl in [
            ("primary_text", "primary_text"),
            ("headline", "headline"),
            ("description", "description"),
            ("cta", "cta (Nút kêu gọi)"),
            ("display_link", "display_link"),
            ("text_in_image", "text_in_image"),
        ]:
            moi_text_rows += f"<tr><th>{html.escape(lbl)}</th><td>{fmt_field_val(cr_moi.get(k))}</td></tr>"
    else:
        moi_text_rows = "<tr><td colspan='2' class='muted'>Chưa chạy Bước 2 (dựng lại mẫu mới).</td></tr>"

    img_moi_path = tim_anh_moi_cua_id(selected_id)
    if cr_moi or img_moi_path or svg_text:
        cr_goc_chk = (moxe_obj.get("creative") or {}) if isinstance(moxe_obj, dict) else {}
        p_txt = html.escape(str(cr_moi.get("primary_text") or ""))
        raw_dlink = None if (cr_goc_chk and not cr_goc_chk.get("display_link")) else cr_moi.get("display_link")
        raw_hline = None if (cr_goc_chk and not cr_goc_chk.get("headline")) else cr_moi.get("headline")
        raw_desc = None if (cr_goc_chk and not cr_goc_chk.get("description")) else cr_moi.get("description")
        raw_cta = None if (cr_goc_chk and not cr_goc_chk.get("cta")) else cr_moi.get("cta")
        d_link = html.escape(str(raw_dlink or ""))
        h_line = html.escape(str(raw_hline or ""))
        desc_txt = html.escape(str(raw_desc or ""))
        cta_txt = html.escape(str(raw_cta or ""))
        _f_parts = []
        if d_link:
            _f_parts.append('<div class="fb-link">' + d_link + "</div>")
        if h_line:
            _f_parts.append('<div class="fb-headline">' + h_line + "</div>")
        if desc_txt:
            _f_parts.append('<div class="fb-desc">' + desc_txt + "</div>")
        _f_left = "<div>" + "".join(_f_parts) + "</div>" if _f_parts else ""
        _f_right = '<div class="fb-cta">' + cta_txt + "</div>" if cta_txt else ""
        fb_footer_html = (
            '<div class="fb-footer">' + _f_left + _f_right + "</div>"
            if (_f_left or _f_right)
            else '<div class="fb-footer"><div class="muted" style="font-size:12px;">Bài đăng dạng ảnh thuần (không dùng thanh liên kết/CTA — giữ đúng khung mẫu gốc)</div></div>'
        )

        if img_moi_path:
            m_ext = img_moi_path.suffix.lower()
            m_mime = "image/png" if m_ext == ".png" else ("image/webp" if m_ext == ".webp" else "image/jpeg")
            m_b64 = base64.b64encode(img_moi_path.read_bytes()).decode("ascii")
            media_block = (
                f'<div class="fb-media-bar">'
                f'<span>Ảnh mới sinh: <code>{html.escape(img_moi_path.name)}</code></span>'
                f'<a class="dl-link" href="data:{m_mime};base64,{m_b64}" download="{html.escape(selected_id)}_moi{html.escape(m_ext)}">Tải ảnh mới</a>'
                f'</div>'
                f'<div class="fb-media"><img src="data:{m_mime};base64,{m_b64}" alt="Ảnh quảng cáo mới" /></div>'
            )
        elif svg_text:
            media_block = f'<div class="fb-media" style="background:#f8fafc;padding:10px;">{svg_text}</div>'
        else:
            media_block = '<div class="fb-media" style="background:#f8fafc;padding:24px;"><span class="muted">Chưa có ảnh mới</span></div>'

        adv_moi = meta_moi.get("advertiser") or "Quảng cáo Mới (Giữ nguyên bộ khung 4 lớp)"
        avatar_ch = html.escape(str(adv_moi).strip()[:2].upper() or "M")
        fb_mockup_html = f"""
        <div class="fb-card">
          <div class="fb-header">
            <div class="fb-avatar">{avatar_ch}</div>
            <div>
              <div class="fb-page">{html.escape(str(adv_moi))}</div>
              <div class="fb-sponsored">Được tài trợ · Giữ cấu trúc từ {html.escape(selected_id)}</div>
            </div>
          </div>
          <div class="fb-primary">{p_txt}</div>
          {media_block}
          {fb_footer_html}
        </div>
        """
    else:
        fb_mockup_html = '<div class="empty-box">Chưa có bản dựng lại. Bấm <b>2. Dựng lại mẫu mới (Ảnh + 5 ô chữ)</b> để sinh ảnh mới và 5 ô chữ mới.</div>'

    if bao_cao_vk:
        diem_tong = bao_cao_vk.get("diem_nhat_quan_tong_the", 0) * 100
        l1_vk = bao_cao_vk.get("lop1") or {}
        l2_vk = bao_cao_vk.get("lop2") or {}
        l3_vk = bao_cao_vk.get("lop3") or {}
        l4_vk = bao_cao_vk.get("lop4") or {}
        l1_s = l1_vk.get("jaccard", 0) * 100
        l2_s = l2_vk.get("jaccard", 0) * 100
        l3_s = l3_vk.get("ti_le_dat", 0) * 100
        l4_s = l4_vk.get("diem_trung_binh_lop4", 0) * 100

        # Chống sao chép & tuân thủ cấu trúc từ bao_cao_kiem_tra.json (hoặc từ quang_cao_moi.kiem_dinh)
        kd = bao_cao_kt or qc_moi.get("kiem_dinh") or {}
        sc = kd.get("chong_sao_chep") or {}
        sc_bad = [k for k, v in sc.items() if isinstance(v, dict) and v.get("nghi_sao_chep")]
        loi_ct = kd.get("loi_cau_truc") or []

        sc_badge = (
            f'<span class="chk-badge warn">Cần rà soát trùng lặp: {html.escape(", ".join(sc_bad))}</span>'
            if sc_bad
            else '<span class="chk-badge">Chống sao chép: ĐẠT (Câu chữ mới)</span>'
        )
        ct_badge = (
            f'<span class="chk-badge warn">Lệch khung: {html.escape("; ".join(loi_ct))}</span>'
            if loi_ct
            else '<span class="chk-badge">Tuân thủ 5 ô chữ &amp; khung: ĐẠT 100%</span>'
        )
        kl_badge = f'<span class="chk-badge {"warn" if diem_tong < 55 else ""}">Kết luận: {html.escape(str(bao_cao_vk.get("ket_luan", "")))}</span>'

        o_khop = l3_vk.get("o_chu_khop") or {}
        o_khop_str = " · ".join(f"{k}: {'✓' if v else '✗'}" for k, v in o_khop.items())

        vk_html = f"""
        <div class="kpi-strip">
          <div class="kpi-item"><div class="v">{diem_tong:.0f}%</div><div class="k">Tổng thể</div></div>
          <div class="kpi-item"><div class="v">{l1_s:.0f}%</div><div class="k">Lớp 1 · Cảm xúc</div></div>
          <div class="kpi-item"><div class="v">{l2_s:.0f}%</div><div class="k">Lớp 2 · Chiến thuật</div></div>
          <div class="kpi-item"><div class="v">{l3_s:.0f}%</div><div class="k">Lớp 3 · Bố cục</div></div>
          <div class="kpi-item"><div class="v">{l4_s:.0f}%</div><div class="k">Lớp 4 · Offer</div></div>
        </div>
        <div class="chk-row">{sc_badge}{ct_badge}{kl_badge}</div>
        <div class="vk-detail">
          <div><b>Lớp 1 (Gốc &rarr; Mới):</b> {html.escape(', '.join(l1_vk.get('cam_xuc_goc') or []))} &rarr; {html.escape(', '.join(l1_vk.get('cam_xuc_mo_xe_nguoc') or []))}</div>
          <div><b>Lớp 2 (Gốc &rarr; Mới):</b> {html.escape(', '.join(l2_vk.get('chien_luoc_goc') or []))} &rarr; {html.escape(', '.join(l2_vk.get('chien_luoc_mo_xe_nguoc') or []))}</div>
          <div><b>Lớp 3 (Khớp 5 ô chữ &amp; chữ ảnh):</b> <code>{html.escape(o_khop_str or '—')}</code></div>
          <div><b>Lớp 4 (Offer):</b> Có offer khớp={l4_vk.get('co_offer_khop')} · Ưu đãi: {html.escape(', '.join(l4_vk.get('uu_dai_goc') or []))} &rarr; {html.escape(', '.join(l4_vk.get('uu_dai_mo_xe_nguoc') or []))}</div>
        </div>
        """
    else:
        vk_html = '<div class="muted">Chưa có dữ liệu kiểm chứng vòng khép kín.</div>'

    page = HTML_TEMPLATE
    replacements = {
        "__OPTIONS_HTML__": options_html,
        "__ALERT_HTML__": alert_html,
        "__SELECTED_ID__": html.escape(input_id),
        "__SEL_API__": "selected" if selected_mode != "rule" else "",
        "__SEL_RULE__": "selected" if selected_mode == "rule" else "",
        "__IMG_STATUS__": html.escape(img_status),
        "__IMG_PREVIEW_HTML__": img_preview_html,
        "__GOC_TEXT_ROWS__": goc_text_rows,
        "__FOUR_LAYERS_HTML__": four_layers_html,
        "__RAW_MEXE_JSON__": html.escape(raw_moxe_json),
        "__FB_MOCKUP_HTML__": fb_mockup_html,
        "__MOI_TEXT_ROWS__": moi_text_rows,
        "__SVG_HTML__": svg_text if svg_text else '<span class="muted">Chưa có Wireframe SVG.</span>',
        "__PROMPT_ANH__": html.escape(prompt_anh or "Chưa có prompt tạo ảnh mới."),
        "__VK_HTML__": vk_html,
        "__RAW_BOKHUNG_JSON__": html.escape(json.dumps(bo_khung or {}, ensure_ascii=False, indent=2)),
    }
    for k, v in replacements.items():
        page = page.replace(k, v)
    return page


class DemoHandler(BaseHTTPRequestHandler):
    def _send_html(self, content: str):
        data = content.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_HEAD(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return
        qs = urllib.parse.parse_qs(parsed.query)
        ad_id = qs.get("id", ["QC_TEST"])[0]
        self._send_html(render_trang_chu(selected_id=ad_id))

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length).decode("utf-8", errors="replace")
        form = urllib.parse.parse_qs(body)

        if self.path == "/run_pipeline":
            ad_id = (form.get("id", ["QC_TEST"])[0]).strip() or "QC_TEST"
            mode = (form.get("mode", ["api"])[0]).strip()
            san_pham = (form.get("san_pham", [""])[0]).strip()
            step_action = (form.get("step_action", ["both"])[0]).strip()

            try:
                nap_env_neu_co(ROOT)
                anh_ten = (form.get("anh_ten_file", [""])[0]).strip()
                anh_b64 = (form.get("anh_base64", [""])[0]).strip()

                if mode == "api" and not lam_sach_api_key(os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or ""):
                    raise RuntimeError(
                        "Chưa thiết lập GEMINI_API_KEY nên chưa chạy được chế độ 'api'. Hãy mở Terminal và chạy:\n"
                        '$env:GEMINI_API_KEY="YOUR_API_KEY"\n'
                        "python demo_web.py"
                    )

                anh_su_dung = ""
                out_dir = ROOT / "dung_lai" / ad_id
                out_dir.mkdir(parents=True, exist_ok=True)
                khung_moxe_path = out_dir / "khung_mo_xe_goc.json"

                if anh_b64:
                    ext = Path(anh_ten).suffix.lower() if anh_ten and Path(anh_ten).suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"} else ".png"
                    anh_dir = ROOT / "anh_test"
                    anh_dir.mkdir(parents=True, exist_ok=True)
                    for old_f in anh_dir.glob(f"{ad_id}.*"):
                        old_f.unlink(missing_ok=True)
                    saved_img = anh_dir / f"{ad_id}{ext}"
                    saved_img.write_bytes(base64.b64decode(anh_b64))
                    try:
                        from PIL import Image
                        with Image.open(saved_img) as im_up:
                            if max(im_up.size) > 1200:
                                im_up.thumbnail((1200, 1200))
                                im_up.save(saved_img)
                    except Exception:
                        pass
                    anh_su_dung = str(saved_img.relative_to(ROOT))
                    if step_action in ("moxe", "both"):
                        khung_moxe_path.unlink(missing_ok=True)
                else:
                    existing_img = tim_anh_goc_cua_id(ad_id, tim_mau_trong_du_lieu_chuan(ad_id))
                    if existing_img:
                        anh_su_dung = str(existing_img.relative_to(ROOT))

                # Nếu bấm Bước 2 mà chưa có kết quả mổ xẻ cho mã này nhưng đã có ảnh gốc -> tự động chạy Bước 1 trước
                if step_action == "dunglai" and not khung_moxe_path.exists() and not (out_dir / "bo_khung.json").exists() and not tim_mau_trong_du_lieu_chuan(ad_id):
                    if anh_su_dung:
                        step_action = "both"
                    else:
                        raise RuntimeError(f"Chưa có dữ liệu mổ xẻ 4 lớp cho mã '{ad_id}'. Hãy tải ảnh lên và bấm '1. Đọc & Mổ xẻ ảnh gốc' trước.")

                ocr_note = ""
                if step_action in ("moxe", "both"):
                    if not anh_su_dung:
                        raise RuntimeError("Bạn chưa chọn ảnh quảng cáo gốc! Hãy tải tệp ảnh lên ở Bước 1 trước.")
                    img_full_path = ROOT / anh_su_dung
                    if mode == "rule":
                        import doc_anh_rule
                        importlib.reload(doc_anh_rule)
                        m_data, _ = doc_anh_rule.phan_tich_anh_rule(img_full_path, ad_id, khung_moxe_path)
                        ocr_note = f" [{(m_data.get('meta') or {}).get('cong_cu_doc', '')}]"
                    else:
                        import mo_xe
                        importlib.reload(mo_xe)
                        mo_xe.phan_tich_anh_api(img_full_path, ad_id, khung_moxe_path)

                    if not khung_moxe_path.exists():
                        raise RuntimeError(f"Không tạo được file kết quả mổ xẻ tại {khung_moxe_path}.")

                nguon_anh_moi = ""
                if step_action in ("dunglai", "both"):
                    if khung_moxe_path.exists():
                        khung_su_dung = str(khung_moxe_path)
                    elif (out_dir / "bo_khung.json").exists():
                        khung_su_dung = str(out_dir / "bo_khung.json")
                    else:
                        khung_su_dung = "du_lieu_chuan_v1.json"

                    if not san_pham:
                        raw_k = doc_json(Path(khung_su_dung), default={})
                        obj_k = raw_k[0] if isinstance(raw_k, list) and raw_k else (raw_k if isinstance(raw_k, dict) else {})
                        if not obj_k or ("layer1" not in obj_k and "lop1" not in obj_k):
                            obj_k = tim_mau_trong_du_lieu_chuan(ad_id)
                        adv_goc = (obj_k.get("meta") or {}).get("advertiser") or ""
                        cr_k = obj_k.get("creative") or {}
                        l1_k = obj_k.get("layer1") or {}
                        l3_k = obj_k.get("layer3") or {}
                        l4_k = obj_k.get("layer4") or {}
                        raw_tii = cr_k.get("text_in_image")
                        tii_str = (
                            " / ".join(str(t) for t in raw_tii if t)
                            if isinstance(raw_tii, list)
                            else str(raw_tii or "")
                        )
                        thong_tin_goc = " | ".join(
                            str(x)
                            for x in [
                                adv_goc,
                                f"Ngành: {l1_k.get('topic')}" if l1_k.get("topic") else "",
                                f"Điểm nhấn: {l3_k.get('focal_element')}" if l3_k.get("focal_element") else "",
                                l4_k.get("promise_text"),
                                cr_k.get("headline"),
                                (cr_k.get("primary_text") or "")[:240],
                                tii_str[:160],
                                l3_k.get("visual_style"),
                            ]
                            if x
                        )
                        san_pham = (
                            f"Giữ đúng sản phẩm, thương hiệu, phong cách đồ họa và cơ chế ưu đãi của mẫu gốc ({thong_tin_goc}), "
                            f"nhưng viết lại toàn bộ câu chữ và bố cục hình ảnh mới 100%, không lặp lại nguyên văn cũ."
                        )

                    cmd_dl = [
                        sys.executable,
                        str(ROOT / "chay_tron_vong.py"),
                        "--id",
                        ad_id,
                        "--khung-goc",
                        khung_su_dung,
                        "--san-pham",
                        san_pham,
                        "--mode",
                        mode,
                        "--unseen",
                    ]
                    sub_env = os.environ.copy()
                    sub_env["PYTHONUTF8"] = "1"
                    sub_env["PYTHONIOENCODING"] = "utf-8"
                    res2 = subprocess.run(
                        cmd_dl,
                        cwd=str(ROOT),
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        env=sub_env,
                    )
                    if res2.returncode != 0:
                        detail = (res2.stderr or res2.stdout or "").strip() or f"Mã lỗi thoát: {res2.returncode}"
                        raise RuntimeError(f"Lỗi khi dựng lại mẫu mới:\n{detail}")

                    qc_moi_data = doc_json(out_dir / "quang_cao_moi.json", default={})
                    bo_khung_data = doc_json(out_dir / "bo_khung.json", default={})
                    prompt_txt = (out_dir / "prompt_anh.txt").read_text(encoding="utf-8") if (out_dir / "prompt_anh.txt").exists() else ""
                    img_goc_ref = ROOT / anh_su_dung if anh_su_dung else tim_anh_goc_cua_id(ad_id)
                    nguon_anh_moi = sinh_anh_quang_cao_moi(
                        ad_id,
                        out_dir,
                        qc_moi_data,
                        bo_khung_data,
                        prompt_txt,
                        mode=mode,
                        img_goc_path=img_goc_ref,
                    )
                    img_moi_f = tim_anh_moi_cua_id(ad_id)
                    if qc_moi_data and bo_khung_data:
                        vk_moi = phan_tich_nguoc_4_lop(
                            qc_moi_data,
                            bo_khung_data,
                            img_path=str(img_moi_f) if (img_moi_f and mode == "rule") else None,
                            mode=mode,
                        )
                        ghi_json(out_dir / "bao_cao_vong_kin_4_lop.json", vk_moi)

                if step_action == "moxe":
                    msg = f"Bước 1 hoàn tất ({mode}){ocr_note}: Đã mổ xẻ xong ảnh gốc ({anh_su_dung}) thành cấu trúc 4 lớp ở cột bên trái."
                elif step_action == "dunglai":
                    msg = f"Bước 2 hoàn tất ({mode}): Đã dựng lại mẫu quảng cáo mới cho {ad_id} ({nguon_anh_moi})."
                else:
                    msg = f"Hoàn tất quy trình ({mode}){ocr_note}: Đã mổ xẻ ảnh gốc ({anh_su_dung}) và dựng lại mẫu mới cho {ad_id} ({nguon_anh_moi})."

                self._send_html(render_trang_chu(selected_id=ad_id, thong_bao=msg, la_loi=False, selected_mode=mode))
            except Exception as ex:
                err_txt = str(ex).strip() or repr(ex)
                if "Lỗi" not in err_txt and "Chưa" not in err_txt:
                    err_txt = f"Lỗi xử lý ({mode}): {err_txt}\n{traceback.format_exc().splitlines()[-1]}"
                self._send_html(render_trang_chu(selected_id=ad_id, thong_bao=err_txt, la_loi=True, selected_mode=mode))

    def log_message(self, format, *args):
        return


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    env_port = (os.environ.get("PORT") or "").strip()
    port = int(env_port) if env_port else 8000
    host = "0.0.0.0" if env_port else "127.0.0.1"
    server = ThreadingHTTPServer((host, port), DemoHandler)
    print(f"Đang chạy Giao diện Web Demo tại: http://{host}:{port}", flush=True)
    if not env_port:
        print("Nhấn Ctrl + C trong Terminal để tắt server.")
        threading.Timer(1.0, lambda: webbrowser.open(f"http://127.0.0.1:{port}")).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nĐã dừng Web Demo.")
        server.server_close()


if __name__ == "__main__":
    main()