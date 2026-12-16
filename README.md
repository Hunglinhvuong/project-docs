# Project Docs Manager

Ứng dụng web Flask quản lý dự án và tự động sinh bộ hồ sơ Word từ các mẫu DOCX đã cấu hình.

## 1. Yêu cầu hệ thống
- Python 3.11+
- Pip để cài đặt thư viện

## 2. Cài đặt
```bash
cd /mnt/d/Recent_Work/ToolCV/QuanLyHoSo/project-docs
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## 3. Khởi tạo database
Database SQLite sẽ được tạo tự động khi khởi động ứng dụng lần đầu.

```bash
python app.py
```

## 4. Chạy ứng dụng
```bash
source .venv/bin/activate
python app.py
```

Truy cập địa chỉ:
- http://127.0.0.1:5000

## 5. Cấu hình biến và mẫu
- Mỗi loại hồ sơ có thư mục cấu hình riêng: `config/<mã_loại>/`
- Khai báo biến trong: `config/<mã_loại>/field_mapping.json`
- Khai báo danh mục tài liệu trong: `config/<mã_loại>/documents.json`
- Danh mục loại hồ sơ trong: `config/project_types.json`
- File DOCX mẫu nằm trong: `templates_word/<mã_loại>/`

Mỗi dự án được gán một loại hồ sơ và chỉ sử dụng các mẫu thuộc loại đó. Có thể thêm loại hồ sơ tại **Template → Thêm loại hồ sơ**; ứng dụng tạo sẵn thư mục cấu hình và thư mục mẫu, đồng thời sao chép danh mục biến làm điểm khởi đầu. Sau đó chọn loại cần quản lý, tải mẫu DOCX lên, rồi khai báo trường và file mẫu trong `documents.json`. Các hồ sơ đã có được giữ nguyên loại mặc định **Dự án đầu tư cáp quang**.

## 6. Sao lưu dữ liệu
```bash
cp -r storage storage-backup-$(date +%Y%m%d-%H%M%S)
cp instance/app.sqlite3 instance/app.sqlite3.backup
```

## 7. Bổ sung biến mới
1. Thêm trường vào `config/<mã_loại>/field_mapping.json`.
2. Khi cần cho một mẫu nào đó dùng biến đó, bổ sung vào `fields` của tài liệu trong `config/<mã_loại>/documents.json`.
3. Đảm bảo `type` là `text` hoặc `date` và `required` đúng logic.
4. Restart ứng dụng nếu cần.

## 8. Bổ sung mẫu Word mới
1. Đặt file DOCX vào `templates_word/<mã_loại>/`.
2. Thêm khai báo trong `config/<mã_loại>/documents.json`.
3. Các biến trong file DOCX phải tồn tại trong `config/<mã_loại>/field_mapping.json`.
4. Các placeholder phải theo cú pháp `{{ ten_du_an }}`.

## 9. Tài liệu Word đầu vào đã kiểm tra
- `a07`, `a21`, `a22`, `a23` được chuẩn hóa đầu vào để dùng với docxtpl.
- Mẫu a21 đã thay dữ liệu ngày cứng bằng biến `patkt_date_pd`.

## 10. Kiểm thử
```bash
source .venv/bin/activate
pytest -q
```

## 11. Nhập dự án từ CSV hoặc JSON
- Mở **Nhập dự án** từ thanh điều hướng hoặc danh sách dự án.
- CSV cần có tiêu đề cột `project_code`, `project_name` và các key tương ứng trong `config/<mã_loại>/field_mapping.json`.
- JSON nhận một object, mảng object, object dạng `{"projects": [...]}`, hoặc một JSON export từ API của ứng dụng.
- Có thể truyền `project_type` bằng mã trong `config/project_types.json`; nếu không có thì hồ sơ dùng loại mặc định.
- Với JSON export, thông tin dự án được lấy từ object `project` và các trường trong `data`.
- File phải mã hóa UTF-8 và không lớn hơn 5 MB. Mã dự án đã tồn tại sẽ cập nhật dự án đó; chỉ các trường có trong bản ghi nhập được cập nhật, còn trường không có sẽ giữ nguyên. Với CSV, cột có ô trống được xem là giá trị cần cập nhật (các trường bắt buộc vẫn phải hợp lệ).
- Nếu một bản ghi sai, các bản ghi hợp lệ khác vẫn được nhập; trang kết quả hiển thị chi tiết dòng/bản ghi lỗi.

## 12. Tên file tài liệu sinh ra
- File được lưu và tải về theo định dạng `<tên file template không gồm .docx>_<tên viết tắt dự án>_vNNN.docx`.
- Ví dụ: `a07. TTr-PD_PATKTuyen_testproject_v001.docx`.
