#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tự kiểm thử bộ công cụ (chạy offline, không cần API key): python kiem_thu.py
Kiểm tra:
  1. Dữ liệu chuẩn (du_lieu_chuan_v1.json) & bộ kiểm tra lược đồ (kiem_tra_du_lieu.py).
  2. Chuẩn hóa cấu trúc 4 lớp (cau_truc_du_lieu.py) & chấm điểm đánh giá (danh_gia.py).
  3. Đọc & chuẩn hóa JSON từ phản hồi AI (mo_xe.py).
  4. Mổ xẻ 1 ảnh quảng cáo mới bằng chế độ rule & tạo prompt (mo_xe.py + doc_anh_rule.py).
  5. Dựng lại quảng cáo mới từ bộ khung, chống sao chép & kiểm tra vòng kín (dung_lai.py).
  6. Chạy trọn vòng khép kín (chay_tron_vong.py --mode rule).
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

KQ = []


def kiem(ten: str, dieu_kien: bool, chi_tiet: str = ""):
    KQ.append(bool(dieu_kien))
    print(("  [PASS] " if dieu_kien else "  [FAIL] ") + ten + (f"  -> {chi_tiet}" if chi_tiet and not dieu_kien else ""))


def chay(cmd: list[str]) -> tuple[int, str]:
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
    r = subprocess.run([sys.executable] + cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    required_files = (
        "cau_truc_du_lieu.py",
        "kiem_tra_du_lieu.py",
        "mo_xe.py",
        "doc_anh_rule.py",
        "dung_lai.py",
        "chay_tron_vong.py",
        "danh_gia.py",
        "schema_quang_cao_v1.json",
        "du_lieu_chuan_v1.json",
    )
    for f in required_files:
        if not os.path.exists(f):
            sys.exit(f"Thiếu file {f} trong thư mục hiện tại")

    sys.path.insert(0, os.getcwd())
    import cau_truc_du_lieu as M
    import chay_tron_vong as CTV
    import dung_lai as DL
    import kiem_tra_du_lieu as kt
    import mo_xe as MX

    with open("schema_quang_cao_v1.json", encoding="utf-8") as f:
        schema = json.load(f)
    with open("du_lieu_chuan_v1.json", encoding="utf-8") as f:
        gold_raw = json.load(f)
    gold = gold_raw if isinstance(gold_raw, list) else list(gold_raw.values())

    tmp = tempfile.mkdtemp(prefix="kt_qc_")
    try:
        # ------------------------------------------------------------------
        print("1. Dữ liệu chuẩn và bộ kiểm tra lược đồ")
        code, out = chay(["kiem_tra_du_lieu.py", "du_lieu_chuan_v1.json", "schema_quang_cao_v1.json"])
        kiem("dữ liệu chuẩn: 0 lỗi, 0 cảnh báo", code == 0 and "LỖI: 0" in out and "CẢNH BÁO: 0" in out, out[-300:])

        bad = json.loads(json.dumps(gold[0]))
        bad["layer3"]["format"] = "Phim"
        e = []
        kt.validate(bad, schema, "X", e)
        kiem("bắt được giá trị ngoài danh sách enum", len(e) == 1, str(e))

        bad2 = json.loads(json.dumps(gold[0]))
        bad2["layer3"]["components"]["logo"] = False
        bad2["layer3"]["positions"]["logo"] = "Trên-Trái"
        kiem("bắt được mâu thuẫn logo / vị trí logo", any("logo" in x for x in kt.check_rules(bad2)[0]))

        # ------------------------------------------------------------------
        print("2. Chuẩn hóa 4 lớp & công cụ đánh giá (danh_gia.py)")
        du_doan_thu = [M.dam_bao_nhat_quan_4_lop(json.loads(json.dumps(item))) for item in gold]
        rule_path = os.path.join(tmp, "du_doan_thu.json")
        with open(rule_path, "w", encoding="utf-8") as f:
            json.dump(du_doan_thu, f, ensure_ascii=False, indent=2)

        code, out = chay(["danh_gia.py", "--chuan", "du_lieu_chuan_v1.json", "--doan", rule_path, "--tap", "all", "--bo-qua-anh"])
        kiem("đánh giá chạy được và tính trung bình 4 lớp", code == 0 and "TRUNG BÌNH 4 LỚP" in out, out[-250:])

        # ------------------------------------------------------------------
        print("3. Trích xuất & chuẩn hóa JSON phản hồi AI")
        ad0 = gold[0]
        lab = {k: ad0[k] for k in ("layer1", "layer2", "layer3", "layer4")}
        lab["language"] = ad0["meta"]["language"]
        md_reply = "Kết quả phân tích:\n```json\n" + json.dumps(lab, ensure_ascii=False) + "\n```"
        parsed = MX.trich_json(md_reply)
        kiem("trích JSON từ phản hồi có hàng rào markdown", isinstance(parsed, dict) and parsed.get("language") == "vi")

        ds_chuan = MX._chuan_hoa_list_enum(["Eager", "nhan_la", "thrifty"], M.L1_SENTIMENT, 1, 3, ["confident"], MX._SENT_MAP)
        kiem("chuẩn hóa danh sách nhãn enum & lọc nhãn lạ", ds_chuan == ["eager", "thrifty"], str(ds_chuan))

        # ------------------------------------------------------------------
        print("4. Nhập 1 ảnh quảng cáo mới (chế độ rule & prompt)")
        try:
            from PIL import Image, ImageDraw

            img_path = os.path.join(tmp, "qc_thu.png")
            im = Image.new("RGB", (800, 960), (255, 255, 255))
            d = ImageDraw.Draw(im)
            d.text((40, 30), "Giam 50% hom nay - Dat hang qua hotline 1900 1234", fill=(20, 20, 20))
            d.rectangle([40, 120, 760, 760], fill=(255, 200, 80))
            d.text((220, 400), "GIAM 50% - MUA NGAY", fill=(180, 0, 0))
            d.rectangle([40, 780, 760, 910], fill=(240, 242, 245))
            d.text((60, 825), "UU DAI GIOI HAN", fill=(15, 23, 42))
            d.rectangle([560, 810, 730, 875], fill=(220, 224, 230))
            d.text((595, 832), "Mua ngay", fill=(15, 23, 42))
            im.save(img_path)

            out_moi = os.path.join(tmp, "moi.json")
            code, out = chay(["mo_xe.py", "--mode", "rule", "--anh", img_path, "--id", "QC_THU", "--ra", out_moi, "--tom-tat"])
            kiem("mổ xẻ ảnh mới (rule): chạy thành công và in tóm tắt 4 lớp", code == 0 and os.path.exists(out_moi) and "LỚP 4" in out, out[-300:])

            with open(out_moi, encoding="utf-8") as f:
                raw_r = json.load(f)
            r = raw_r[0] if isinstance(raw_r, list) else raw_r
            e_r = []
            kt.validate(r, schema, "QC_THU", e_r)
            err_rules, _ = kt.check_rules(r)
            kiem("JSON sinh ra từ ảnh đạt 100% lược đồ & quy tắc nhất quán", len(e_r) == 0 and len(err_rules) == 0, str(e_r + err_rules))

            out_pr = os.path.join(tmp, "prompt_mo_xe.txt")
            code_p, out_p = chay(["mo_xe.py", "--mode", "prompt", "--anh", img_path, "--id", "QC_THU", "--ra", out_pr])
            kiem("chế độ prompt tạo được hướng dẫn mổ xẻ", code_p == 0 and (os.path.exists(out_pr) or len(out_p.strip()) > 100), out_p[-200:])
        except ImportError:
            print("  [BỎ QUA] chưa cài Pillow (pip install pillow)")

        # ------------------------------------------------------------------
        print("5. Dựng lại từ bộ khung & kiểm định 3 tầng (dung_lai.py)")
        dl_dir = os.path.join(tmp, "dl")
        code, out = chay([
            "dung_lai.py",
            "--khung", "du_lieu_chuan_v1.json",
            "--id", "QC01",
            "--mode", "khung",
            "--san-pham", "Trà sữa Mộc, giảm 30% ly thứ hai",
            "--ra-dir", dl_dir,
        ])
        kiem("chế độ khung chạy được", code == 0, out[-300:])

        try:
            ET.parse(os.path.join(dl_dir, "khung_bo_cuc.svg"))
            svg_ok = True
        except Exception:
            svg_ok = False
        kiem("file SVG khung bố cục hợp lệ", svg_ok)

        with open(os.path.join(dl_dir, "bo_khung.json"), encoding="utf-8") as f:
            khung_txt = f.read()
        tu_goc = [t for t in ("Classic", "thepizzacompany", "20.000", "Pizza Company", "1900 6066") if t.lower() in json.dumps(ad0, ensure_ascii=False).lower()]
        kiem("bộ khung đã rút gọn KHÔNG chứa câu chữ/thương hiệu gốc", not any(t.lower() in khung_txt.lower() for t in tu_goc), str(tu_goc))

        goc_txt = [ad0["creative"].get(k) for k in ("primary_text", "headline", "description", "text_in_image")] + [ad0["layer4"].get("promise_text")]
        moi = {
            "primary_text": "Cuối tuần này mời bạn thưởng thức trà sữa Mộc, ly thứ hai chỉ còn một nửa giá.",
            "headline": "Ly thứ hai giảm 30% cuối tuần",
            "description": None,
            "text_in_image": ["Ly thứ hai -30%"],
            "display_link": "trasuamoc.vn",
        }
        kq_sc = DL.kiem_tra_sao_chep(moi, goc_txt)
        kiem("nội dung mới hoàn toàn: không bị nghi sao chép", not any(v["nghi_sao_chep"] for v in kq_sc.values()), str(kq_sc))

        copy = dict(moi)
        copy["primary_text"] = (ad0["creative"].get("primary_text") or "")[:120]
        if copy["primary_text"]:
            kiem("bắt được đoạn chép nguyên từ quảng cáo gốc", DL.kiem_tra_sao_chep(copy, goc_txt)["primary_text"]["nghi_sao_chep"])

        khung_rut_gon = DL.rut_gon_khung(ad0)
        loi_ct = DL.kiem_tra_cau_truc(
            khung_rut_gon,
            {"primary_text": None, "cta": "Mua ngay", "headline": "x", "description": None, "text_in_image": ["a"]},
        )
        kiem("bắt được ô chữ còn thiếu so với khung", len(loi_ct) >= 1, str(loi_ct))

        gen = {**moi, "cta": "Đặt hàng ngay", "image_brief": {"chu_the": "ly trà sữa"}, "noi_dung_offer": {"hua_gi": "giảm 30%"}}
        vk = DL.vong_kin(ad0, gen, schema, "rule")
        kiem("kiểm tra vòng kín (mổ xẻ ngược đối chiếu 4 lớp) chạy được", "diem_nhat_quan_4_lop" in vk and "L4_diem_trung_binh" in vk, str(vk))

        # ------------------------------------------------------------------
        print("6. Quy trình trọn vòng khép kín (chay_tron_vong.py)")
        bk_chuan = M.trich_bo_khung_chuan(ad0)
        bao_cao_ctv = CTV.phan_tich_nguoc_4_lop(gen, bk_chuan, mode="rule")
        kiem("chay_tron_vong.phan_tich_nguoc_4_lop trả về đủ 4 lớp", all(k in bao_cao_ctv for k in ("lop1", "lop2", "lop3", "lop4")), str(bao_cao_ctv))

    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print(f"\nKẾT QUẢ: {sum(KQ)}/{len(KQ)} kiểm tra đạt")
    sys.exit(0 if all(KQ) else 1)


if __name__ == "__main__":
    main()