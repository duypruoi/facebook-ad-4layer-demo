#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Kiểm tra bộ dữ liệu chuẩn (JSON) theo lược đồ v1.0 và các quy tắc nhất quán (bản v1.1).
Cách dùng:  python kiem_tra_du_lieu.py du_lieu_chuan_v1.json [schema_quang_cao_v1.json]
Không cần cài thêm thư viện (có bộ kiểm tra riêng đọc file lược đồ).
Kết quả: LỖI (phải sửa) và CẢNH BÁO (cần xem lại)."""
import json
import re
import sys


def _type_ok(v, t):
    return {
        "object": isinstance(v, dict),
        "array": isinstance(v, list),
        "string": isinstance(v, str),
        "boolean": isinstance(v, bool),
        "integer": isinstance(v, int) and not isinstance(v, bool),
        "null": v is None,
    }.get(t, False)


def validate(inst, sch, path, errs):
    if "type" in sch:
        ts = sch["type"] if isinstance(sch["type"], list) else [sch["type"]]
        if not any(_type_ok(inst, t) for t in ts):
            errs.append(f"{path}: sai kiểu dữ liệu (cần {ts})")
            return
    if "enum" in sch and inst not in sch["enum"]:
        errs.append(f"{path}: giá trị {inst!r} không nằm trong danh sách cho phép")
        return
    if isinstance(inst, dict):
        for k in sch.get("required", []):
            if k not in inst:
                errs.append(f"{path}: thiếu trường '{k}'")
        props = sch.get("properties", {})
        for k, v in inst.items():
            if k in props:
                validate(v, props[k], f"{path}.{k}", errs)
            elif sch.get("additionalProperties") is False:
                errs.append(f"{path}: trường lạ '{k}'")
    if isinstance(inst, list):
        if "minItems" in sch and len(inst) < sch["minItems"]:
            errs.append(f"{path}: cần ít nhất {sch['minItems']} phần tử")
        if "maxItems" in sch and len(inst) > sch["maxItems"]:
            errs.append(f"{path}: tối đa {sch['maxItems']} phần tử")
        if sch.get("uniqueItems") and len(set(map(json.dumps, inst))) != len(inst):
            errs.append(f"{path}: có phần tử trùng")
        for i, x in enumerate(inst):
            if "items" in sch:
                validate(x, sch["items"], f"{path}[{i}]", errs)


NA = "Không áp dụng (không có offer)"
NOO = "Không có offer"


def check_rules(ad):
    errs, warns = [], []
    if not isinstance(ad, dict):
        return ["Bản ghi quảng cáo không phải dict"], []
    q = ad.get("id", "?")
    l1 = ad.get("layer1") or {}
    l2 = ad.get("layer2") or {}
    l3 = ad.get("layer3") or {}
    l4 = ad.get("layer4") or {}
    cr = ad.get("creative") or {}

    if not all(isinstance(x, dict) and x for x in (l1, l2, l3, l4, cr)):
        return [f"{q}: thiếu một trong các khối layer1..layer4 hoặc creative"], []

    # Lớp 2
    for f, v in l2["by_field"].items():
        if v["status"] == "labeled" and not v["strategies"]:
            errs.append(f"{q} L2.{f}: status=labeled nhưng chưa có chiến lược")
        if v["status"] != "labeled" and v["strategies"]:
            errs.append(f"{q} L2.{f}: status={v['status']} thì không được có chiến lược")
    if "Unclear" in l2["overall"] and len(l2["overall"]) > 1:
        errs.append(f"{q} L2.overall: 'Unclear' không đi cùng nhãn khác")
    if l1["strategies"].count("Unclear") and len(l1["strategies"]) > 1:
        errs.append(f"{q} L1.strategies: 'Unclear' không đi cùng nhãn khác")
    used = {s for v in l2["by_field"].values() for s in v["strategies"]}
    for s in l2["overall"]:
        if s not in used:
            warns.append(f"{q} L2: nhãn tổng thể '{s}' không xuất hiện ở ô nào (kiểm tra bằng chứng)")

    # Lớp 3
    c, p = l3["components"], l3["positions"]
    if not c["logo"] and p["logo"] != "Không có":
        errs.append(f"{q} L3: không có logo thì vị trí logo phải là 'Không có'")
    if c["logo"] and p["logo"] == "Không có":
        errs.append(f"{q} L3: có logo thì vị trí logo không được là 'Không có'")
    if not c["product"] and p["product"] != "Không có":
        errs.append(f"{q} L3: không có sản phẩm thì vị trí phải là 'Không có'")
    if not c["overlay_text"] and (l3["text_ratio"] != "Không có chữ" or p["text_block"] != "Không có"):
        errs.append(f"{q} L3: không có chữ đè ảnh thì tỉ lệ chữ và vị trí khối chữ phải là 'Không có chữ'/'Không có'")
    if c["overlay_text"] and (l3["text_ratio"] == "Không có chữ" or p["text_block"] == "Không có"):
        errs.append(f"{q} L3: có chữ đè ảnh thì tỉ lệ chữ và vị trí khối chữ không được là 'Không có'")

    # Lớp 4
    types = l4["promise_types"]
    if NOO in types and (len(types) > 1 or l4["has_offer"]):
        errs.append(f"{q} L4: 'Không có offer' phải đứng một mình và has_offer=false")
    if l4["has_offer"] and NOO in types:
        errs.append(f"{q} L4: has_offer=true nhưng loại ưu đãi là 'Không có offer'")
    if not l4["has_offer"] and types != [NOO]:
        errs.append(f"{q} L4: has_offer=false thì loại ưu đãi phải là ['{NOO}']")
    if not l4["has_offer"] and types == [NOO]:
        if l4["conditions"] != [NA]:
            errs.append(f"{q} L4: không có offer thì điều kiện phải là '{NA}'")
        if l4["completeness"] != NA:
            errs.append(f"{q} L4: không có offer thì 'đủ 3 phần' phải là '{NA}'")
    if l4["completeness"] == NA and types != [NOO]:
        errs.append(f"{q} L4: '{NA}' chỉ dùng khi không có offer")
    if l4["has_offer"] and NA in l4["conditions"]:
        errs.append(f"{q} L4: có offer thì điều kiện không được là '{NA}'")

    # Nhất quán giữa nội dung gốc, Lớp 2 và Lớp 3
    for key, tf in (("primary_text", "primary"), ("headline", "headline"), ("description", "description")):
        seen = cr.get(key) is not None
        st = l2["by_field"][key]["status"]
        role = l3["text_fields"][tf]["role"]
        if not seen and st != "not_visible" and l2["by_field"][key]["strategies"] != ["Unclear"]:
            warns.append(f"{q}: chưa có chữ của {key} nhưng L2 ghi '{st}' (bổ sung chữ hoặc đổi thành not_visible)")
        if seen and st == "not_visible":
            warns.append(f"{q}: có chữ của {key} nhưng L2 ghi not_visible")
        if (role == "Không thấy") != (st == "not_visible"):
            warns.append(f"{q}: vai trò L3 của {key} ('{role}') không khớp trạng thái L2 ('{st}')")
        if (role == "Lặp lại ô khác") != (st == "duplicate"):
            warns.append(f"{q}: 'Lặp lại' ở L3 và L2 của {key} không khớp")

    # Kiểm tra ghi chú điền nhầm vào trường nội dung gốc
    for key in ("primary_text", "headline", "description", "cta", "display_link", "text_in_image"):
        v = cr.get(key)
        if isinstance(v, str) and re.search(r"chưa dịch|không đọc được|không thấy|^\(.*\)$", v.strip(), flags=re.I):
            warns.append(
                f"{q}: creative.{key} trông như ghi chú, không phải chữ thật của quảng cáo ({v[:40]!r}); để null và ghi ghi chú ở creative.notes"
            )
    return errs, warns


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else "du_lieu_chuan_v1.json"
    spath = sys.argv[2] if len(sys.argv) > 2 else "schema_quang_cao_v1.json"
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    with open(spath, encoding="utf-8") as f:
        schema = json.load(f)
    if isinstance(data, dict):
        data = [data]

    all_e, all_w, ids = [], [], set()
    for ad in data:
        e = []
        validate(ad, schema, ad.get("id", "?"), e)
        if ad.get("id") in ids:
            e.append(f"{ad.get('id')}: trùng ID")
        ids.add(ad.get("id"))
        all_e += e
        if not e:
            ee, ww = check_rules(ad)
            all_e += ee
            all_w += ww
    print(f"Đã kiểm tra {len(data)} quảng cáo.")
    print(f"LỖI: {len(all_e)}")
    for x in all_e:
        print("  -", x)
    print(f"CẢNH BÁO: {len(all_w)}")
    for x in all_w:
        print("  -", x)
    sys.exit(1 if all_e else 0)


if __name__ == "__main__":
    main()