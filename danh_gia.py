#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Đo độ chính xác của công cụ mổ xẻ: so file dự đoán với dữ liệu chuẩn.
Cách dùng:  python danh_gia.py --chuan du_lieu_chuan_v1.json --doan du_doan_rule.json --tap tune [--xlsx bao_cao.xlsx]
Quy tắc: dùng --tap tune để chỉnh công cụ; chỉ chạy --tap test MỘT LẦN ở cuối (không chỉnh theo kết quả test).
Quảng cáo mà công cụ không tạo được JSON hợp lệ được tính là sai toàn bộ (điểm 0), không bị bỏ qua."""
import argparse
import json
import statistics


def _as_set(val):
    if val is None:
        return set()
    if isinstance(val, str):
        return {val} if val.strip() else set()
    if isinstance(val, (list, tuple, set)):
        return {str(x) for x in val if x is not None and str(x).strip()}
    return {str(val)}


def jaccard(a, b):
    sa, sb = _as_set(a), _as_set(b)
    return 1.0 if not sa and not sb else len(sa & sb) / len(sa | sb)


def hit(a, b):
    return 1.0 if _as_set(a) & _as_set(b) else 0.0


def eq(a, b):
    return 1.0 if a == b else 0.0


def get(d, *path):
    for k in path:
        if not isinstance(d, dict):
            return None
        d = d.get(k)
    return d


# (tên chỉ số, hàm lấy giá trị, hàm so)
L1 = [
    ("L1 topic", lambda a: get(a, "layer1", "topic"), eq),
    ("L1 sentiment (Jaccard)", lambda a: get(a, "layer1", "sentiments"), jaccard),
    ("L1 sentiment (trùng ≥1)", lambda a: get(a, "layer1", "sentiments"), hit),
    ("L1 strategies (Jaccard)", lambda a: get(a, "layer1", "strategies"), jaccard),
]
L2 = (
    [
        ("L2 tổng thể (Jaccard)", lambda a: get(a, "layer2", "overall"), jaccard),
        ("L2 tổng thể (trùng ≥1)", lambda a: get(a, "layer2", "overall"), hit),
    ]
    + [
        (f"L2 trạng thái {k}", (lambda k: lambda a: get(a, "layer2", "by_field", k, "status"))(k), eq)
        for k in ("primary_text", "headline", "description", "image")
    ]
    + [
        (f"L2 chiến lược {k} (Jaccard)", (lambda k: lambda a: get(a, "layer2", "by_field", k, "strategies"))(k), jaccard)
        for k in ("primary_text", "headline", "description", "image")
    ]
)
L3F = [
    ("format", ("layer3", "format")),
    ("aspect_ratio", ("layer3", "aspect_ratio")),
    ("layout_type", ("layer3", "layout_type")),
    ("text_ratio", ("layer3", "text_ratio")),
    ("logo", ("layer3", "components", "logo")),
    ("product", ("layer3", "components", "product")),
    ("human", ("layer3", "components", "human")),
    ("overlay_text", ("layer3", "components", "overlay_text")),
    ("vị trí logo", ("layer3", "positions", "logo")),
    ("vị trí sản phẩm", ("layer3", "positions", "product")),
    ("vị trí khối chữ", ("layer3", "positions", "text_block")),
    ("vai trò Primary", ("layer3", "text_fields", "primary", "role")),
    ("độ dài Primary", ("layer3", "text_fields", "primary", "length")),
    ("vai trò Headline", ("layer3", "text_fields", "headline", "role")),
    ("vai trò Description", ("layer3", "text_fields", "description", "role")),
]
L3 = [(f"L3 {n}", (lambda p: lambda a: get(a, *p))(p), eq) for n, p in L3F]
L4 = [
    ("L4 có offer", lambda a: get(a, "layer4", "has_offer"), eq),
    ("L4 loại ưu đãi (Jaccard)", lambda a: get(a, "layer4", "promise_types"), jaccard),
    ("L4 điều kiện (Jaccard)", lambda a: get(a, "layer4", "conditions"), jaccard),
    ("L4 kênh nhận (Jaccard)", lambda a: get(a, "layer4", "how_to_get", "channels"), jaccard),
    ("L4 đủ 3 phần", lambda a: get(a, "layer4", "completeness"), eq),
]
LAYERS = [("Lớp 1", L1), ("Lớp 2", L2), ("Lớp 3", L3), ("Lớp 4", L4)]

ANH_THUAN = {
    "L3 format",
    "L3 aspect_ratio",
    "L3 layout_type",
    "L3 text_ratio",
    "L3 logo",
    "L3 product",
    "L3 human",
    "L3 overlay_text",
    "L3 vị trí logo",
    "L3 vị trí sản phẩm",
    "L3 vị trí khối chữ",
}


def _nap_danh_sach_ad(path: str) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        raw = json.load(f)
    if isinstance(raw, list):
        return [x for x in raw if isinstance(x, dict)]
    if isinstance(raw, dict):
        if "id" in raw:
            return [raw]
        return [v for v in raw.values() if isinstance(v, dict)]
    return []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chuan", default="du_lieu_chuan_v1.json")
    ap.add_argument("--doan", required=True)
    ap.add_argument("--tap", choices=["tune", "test", "all"], default="tune")
    ap.add_argument("--xlsx", default=None)
    ap.add_argument(
        "--bo-qua-anh",
        action="store_true",
        help="Bỏ các chỉ số Lớp 3 phụ thuộc hình ảnh (dùng khi đánh giá chế độ chỉ đọc chữ)",
    )
    a = ap.parse_args()

    gold_all = _nap_danh_sach_ad(a.chuan)
    gold = [x for x in gold_all if a.tap == "all" or x.get("split") == a.tap]
    pred_list = _nap_danh_sach_ad(a.doan)
    pred = {x["id"]: x for x in pred_list if x.get("id")}

    n = len(gold)
    co = sum(1 for g in gold if g.get("id") in pred)
    pct_co = (100 * co / n) if n else 0.0
    print(f"Tập {a.tap}: {n} quảng cáo; có JSON hợp lệ: {co}/{n} ({pct_co:.0f}%). Quảng cáo thiếu bị tính 0 điểm.")
    if not gold:
        return

    per_ad = {g["id"]: {} for g in gold}
    rows = []
    for ln, metrics in LAYERS:
        means = []
        for name, fn, cmp in metrics:
            if a.bo_qua_anh and name in ANH_THUAN:
                continue
            vals = []
            for g in gold:
                gid = g["id"]
                s = cmp(fn(g), fn(pred[gid])) if gid in pred else 0.0
                vals.append(s)
                per_ad[gid][name] = s
            m = statistics.mean(vals)
            means.append(m)
            rows.append((ln, name, m))
        if means:
            rows.append((ln, "TRUNG BÌNH LỚP", statistics.mean(means)))

    cur = None
    for ln, name, m in rows:
        if ln != cur:
            print(f"\n{ln}")
            cur = ln
        print(f"  {name:<34}{100 * m:6.1f}%")
    tb = statistics.mean(m for ln, name, m in rows if name == "TRUNG BÌNH LỚP")
    print(f"\nTRUNG BÌNH 4 LỚP: {100 * tb:.1f}%")

    if a.xlsx:
        import openpyxl

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Tong_hop"
        ws.append(["Lớp", "Chỉ số", "Điểm (0-1)"])
        for r in rows:
            ws.append([r[0], r[1], round(r[2], 3)])
        ws.append(["", "TRUNG BÌNH 4 LỚP", round(tb, 3)])
        ws.append(["", "Quảng cáo có JSON hợp lệ", f"{co}/{n}"])
        w2 = wb.create_sheet("Tung_QC")
        names = [r[1] for r in rows if r[1] != "TRUNG BÌNH LỚP"]
        w2.append(["ID"] + names)
        for g in gold:
            w2.append([g["id"]] + [round(per_ad[g["id"]][nm], 2) for nm in names])
        ws.column_dimensions["B"].width = 36
        wb.save(a.xlsx)
        print(f"Đã ghi {a.xlsx}")


if __name__ == "__main__":
    main()