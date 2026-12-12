# Báo cáo & Mã nguồn Tuần 8: Công cụ Mổ xẻ & Dựng lại Quảng cáo Facebook (Cấu trúc 4 Lớp)

**Sinh viên thực hiện:** Vũ Khánh Duy
**Đề tài:** Xây dựng công cụ mổ xẻ một mẫu quảng cáo Facebook đang chạy tốt, sau đó dựng lại một mẫu quảng cáo mới mang đúng bộ khung cấu trúc đó (hình ảnh và câu chữ mới hoàn toàn, xử lý đồng thời cả ảnh lẫn 5 ô chữ Facebook).


## . Phân biệt 2 chế độ xử lý trên Web (`api` vs `rule`)
* **Chế độ `api` (Chế độ vận hành chính thức — Khuyến nghị):** Sử dụng Gemini Multimodal API để đọc hiểu mọi ảnh chụp bài quảng cáo Facebook tải lên, trích xuất 5 ô chữ + cấu trúc 4 lớp, sinh lại hình ảnh mới (tham chiếu phong cách & bảng màu ảnh gốc) cùng 5 ô chữ mới hoàn toàn, đồng thời đối chiếu ngược vòng khép kín. *(Cần thiết lập `GEMINI_API_KEY` trước khi chạy)*.
* **Chế độ `rule` (Baseline Offline — Không cần API Key):** Chạy hoàn toàn cục bộ trên máy bằng thuật toán phân tích hình học lưới $3\times 3$, trích xuất bảng màu chủ đạo, nhận diện thanh CTA và đọc chữ tiếng Việt đa vùng bằng EasyOCR, sau đó dựng poster mẫu mới theo đúng bố cục gốc.

---

## . Hướng dẫn cài đặt & chạy Web Demo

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