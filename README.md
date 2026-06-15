# 🎬 Tool VietSub AI Pro (Trung - Việt)

Công cụ tự động hóa quy trình dịch thuật phụ đề video (SRT) từ tiếng Trung sang tiếng Việt. Dự án được trợ lực bởi sức mạnh của **Google Gemini AI (LLM)** kết hợp cùng hệ thống **Từ điển cục bộ (Placeholder Dictionary)** do chính tác giả xây dựng để giải quyết triệt để bài toán dịch sai thuật ngữ chuyên ngành (Tiên Hiệp, Kiếm Hiệp, Tên riêng).

## ✨ Tính năng nổi bật

* **🤖 Dịch thuật thông minh bằng LLM:** Khai thác API của Google Gemini để dịch câu từ với văn phong tự nhiên, trôi chảy và phù hợp với ngữ cảnh thay vì dịch word-by-word.
* **🛡️ Thuật toán Placeholder (Bọc biến thế thân):** Tự động nhận diện, trích xuất và khóa các thuật ngữ tiếng Trung dựa trên `local_dictionary.json` trước khi gửi prompt cho AI. Đảm bảo AI **không bao giờ** bị ảo giác (hallucination) hay dịch sai tên nhân vật, cảnh giới, pháp bảo.
* **🔄 Xử lý luồng dữ liệu lớn:** Tự động chia nhỏ tệp (batch processing) và tích hợp cơ chế chống lỗi (Retry/Timeout/Rate-limit) để xử lý mượt mà các file sub dài hàng nghìn dòng.
* **⚙️ Tích hợp FFmpeg:** Luồng xử lý sẵn sàng kết hợp với thư viện FFmpeg để trích xuất âm thanh, đồng bộ thời gian và render trực tiếp phụ đề cứng (hardsub) vào video.

## 🧠 Thuật toán Placeholder hoạt động như thế nào?
Điểm sáng của dự án là việc kiểm soát hoàn toàn LLM bằng tiền xử lý (Pre-processing) và hậu xử lý (Post-processing):
1. **Pre-processing:** Quét file SRT gốc, tìm các từ có trong `local_dictionary.json` (VD: `大成圣体`). Thay thế từ đó bằng một biến định danh (VD: `[P001]`).
2. **LLM Translation:** Gửi câu đã bọc biến cho Gemini AI (VD: "Hắn sở hữu `[P001]`"). AI sẽ dịch phần ngữ pháp xung quanh và giữ nguyên biến `[P001]`.
3. **Post-processing:** Quét câu trả lời của AI, mở khóa biến `[P001]` và nhét cụm từ tiếng Việt chuẩn (`Đại Thành Thánh Thể`) vào vị trí tương ứng.

## 🛠️ Yêu cầu hệ thống (Prerequisites)

Do nguyên tắc quản lý mã nguồn (không lưu trữ tệp thực thi dung lượng lớn), các tệp của **FFmpeg** (.exe) không được đẩy lên repository này. Để chạy dự án tại local, vui lòng làm theo các bước sau:

1. **Python 3.8+**
2. **Cài đặt thư viện phụ thuộc:**
    Mở terminal và chạy lệnh:
    `pip install google-generativeai`

3. **Cài đặt FFmpeg (Bắt buộc để xử lý Video):**
   * Truy cập trang chủ: https://ffmpeg.org/download.html
   * Tải bản build Windows (.zip) và giải nén.
   * Lấy 3 file: `ffmpeg.exe`, `ffplay.exe`, `ffprobe.exe` (trong thư mục `bin`) và đặt trực tiếp vào cùng thư mục chứa file `tool_srt.py`.

## 🚀 Hướng dẫn sử dụng

1. **Clone repository:**
    `git clone https://github.com/thanhtung0602/Tool_VietSub_AI.git`
    `cd Tool_VietSub_AI`

2. **Cấu hình API Key:**
   * Lấy API Key miễn phí tại Google AI Studio.
   * Nhập Key vào giao diện ứng dụng.

3. **Tuỳ chỉnh Từ điển:**
   Mở file `local_dictionary.json` và thêm các cặp từ Hán-Việt chuyên ngành của bạn để thuật toán Placeholder hoạt động theo ý muốn.

4. **Khởi chạy ứng dụng:**
    `python tool_srt.py`

5. **Chọn tệp `.srt` hoặc tệp `Draft_content.json` tiếng Trung vào GUI và bắt đầu dịch thuật.**

## 📝 Cấu trúc dự án

* `tool_srt.py`: File mã nguồn chính, chứa giao diện UI và logic gọi API, xử lý tệp tin.
* `local_dictionary.json`: Cơ sở dữ liệu JSON chứa hàng trăm thuật ngữ Tiên Hiệp/Kiếm Hiệp chuyên sâu.

## 🤝 Tác giả
* **Lê Thanh Tùng** - *Fullstack/Python Developer*
* Dự án được xây dựng với mục tiêu ứng dụng AI vào tự động hóa quy trình sáng tạo nội dung.
