# Công cụ Mổ xẻ & Dựng lại Quảng cáo Facebook (Cấu trúc 4 Lớp)

[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/duypruoi/facebook-ad-4layer-demo/blob/main/Chay_Demo_Tren_Colab.ipynb)

**Sinh viên thực hiện:** Vũ Khánh Duy  
**Nội dung:** Công cụ phân tích (mổ xẻ) một mẫu quảng cáo Facebook theo cấu trúc 4 lớp (nội dung & cảm xúc, chiến thuật thuyết phục, bố cục hình ảnh & 5 ô chữ, cơ chế offer), sau đó dựng lại mẫu quảng cáo mới giữ đúng bộ khung cấu trúc đó với hình ảnh và câu chữ mới hoàn toàn.

---

## 1. Hai chế độ xử lý trên Web (`api` vs `rule`)

* **Chế độ `api` (Chế độ đầy đủ — cần `GEMINI_API_KEY`):** Dùng Gemini API để đọc hiểu ảnh chụp bài quảng cáo Facebook, trích xuất 5 ô chữ và cấu trúc 4 lớp, sinh hình ảnh mới (tham chiếu phong cách và bảng màu ảnh gốc) cùng 5 ô chữ mới, đồng thời kiểm chứng ngược 4 lớp.
* **Chế độ `rule` (Offline / Baseline — không cần API Key):** Phân tích hình học lưới `3x3`, bảng màu chủ đạo, bố cục/CTA và nhận diện chữ tiếng Việt bằng `EasyOCR`, sau đó dựng lại mẫu mới theo bộ khung 4 lớp.

---

## 2. Cách nhanh nhất để Thầy/Cô chạy thử (Google Colab — Không cần cài đặt)

1. Bấm nút **Open in Colab** ở đầu trang này (hoặc mở trực tiếp file `Chay_Demo_Tren_Colab.ipynb` trên Google Colab).
2. *(Tùy chọn)* Nếu muốn test chế độ **`api`**, dán `GEMINI_API_KEY` vào ô tham số ở cell khởi động web; nếu chỉ test chế độ **`rule`**, có thể để trống.
3. Chọn menu **Runtime → Run all** (hoặc nhấn `Ctrl + F9`) và đợi khoảng 1–2 phút ở lượt chạy đầu tiên để tải mã nguồn, cài thư viện và khởi tạo mô hình OCR.
4. Bấm vào đường link giao diện web được in ra ở cuối cell khởi động để sử dụng trực tiếp trên trình duyệt.

> **Lưu ý:** Không dán API Key trực tiếp vào mã nguồn lưu trên GitHub; nếu có nhập key để test trên Colab, hãy xóa trống trước khi lưu notebook.

---

## 3. Chạy trực tiếp trên máy cá nhân (`localhost`)

### Bước 1: Cài đặt thư viện

pip install -r requirements.txt

### Bước 2: Xem nhanh các kết quả đã chạy sẵn (Không cần API Key)
1. Khởi động web server:
       python demo_web.py
2. Mở trình duyệt tại địa chỉ: `127.0.0.1:8000`
3. Ở thanh công cụ góc trên bên phải (**Xem mẫu có sẵn**), chọn một mã quảng cáo (ví dụ: `QC_Tét1`, `QC_hohoo`, `QC01`...) và bấm **Mở mẫu** để xem đầy đủ ảnh gốc, kết quả mổ xẻ 4 lớp, bài quảng cáo Facebook mới và bảng điểm kiểm chứng giữ cấu trúc.

### Bước 3: Chạy thử trực tiếp với ảnh quảng cáo bất kỳ (Chế độ `api`)
1. Thiết lập biến môi trường `GEMINI_API_KEY` trước khi chạy server (Windows PowerShell):
       $env:GEMINI_API_KEY="DAN_API_KEY_CUA_THAY_VAO_DAY"
       $env:MO_HINH="gemini-3.5-flash-lite"
       $env:PYTHONUTF8=1; $env:PYTHONIOENCODING="utf-8"
       python demo_web.py
2. Trên giao diện web:
   - Nhập mã quảng cáo mới ở **Bước 1**, tải lên **ảnh chụp trọn bài quảng cáo Facebook** (gồm cả khung ảnh lẫn 5 ô chữ xung quanh), chọn chế độ **`api`**.
   - Ở **Bước 2**, có thể để trống (để giữ nguyên sản phẩm gốc nhưng viết lại câu chữ & hình ảnh mới 100%) hoặc nhập thông tin sản phẩm khác để áp bộ khung sang ngành hàng mới.
   - Bấm **Chạy trọn quy trình (Bước 1 -> Bước 2)** và xem kết quả đối chiếu ở 2 cột bên dưới.