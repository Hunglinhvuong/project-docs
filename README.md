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

## 13. Deploy trên Ubuntu cho mạng nội bộ

Hướng dẫn này chạy ứng dụng trực tiếp từ repository hiện có, bằng tài khoản `ubuntu`; không chuyển mã nguồn sang `/opt` hoặc tạo user dịch vụ riêng. Gunicorn phục vụ Flask trên loopback, còn Nginx chỉ cho phép CIDR mạng LAN đã cấu hình.

### Xác định CIDR LAN

Trên server, chạy:

```bash
ip -4 route
```

Tìm route mạng nội bộ trên card mạng đang dùng, thường có dạng `192.168.x.0/24 dev ... scope link src 192.168.x.y`. Xác nhận đúng subnet và subnet mask với quản trị mạng/router của bạn; không dùng IP đơn lẻ hoặc đoán `/24`. Ghi lại CIDR, ví dụ `192.168.10.0/24`, rồi thay `LAN_CIDR` bên dưới bằng giá trị thực tế. Nếu người dùng truy cập qua VPN, cần thêm CIDR VPN được phép.

### Cài dependencies và cấu hình secret

Đăng nhập bằng user `ubuntu`, vào đúng thư mục repository đã clone và xác nhận vị trí:

```bash
cd /duong/dan/toi/project-docs
REPO_DIR="$(pwd -P)"
printf 'Repository: %s\n' "$REPO_DIR"
test -f "$REPO_DIR/app.py"
```

Không chạy các lệnh sau bằng `sudo` trừ khi có `sudo` riêng trong lệnh. Đảm bảo user `ubuntu` có quyền ghi vào repository, đặc biệt `instance/`, `storage/`, `config/` và `templates_word/` (ứng dụng ghi database, hồ sơ sinh ra và các mẫu/cấu hình tải lên). Nếu repository đang thuộc user khác, đổi owner để process chạy cùng user `ubuntu` có thể ghi:

```bash
sudo chown -R ubuntu:ubuntu "$REPO_DIR"
```

Cài các gói hệ thống, tạo virtualenv trong repository và cài dependencies:

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip nginx
python3 --version
python3 -m venv "$REPO_DIR/.venv"
"$REPO_DIR/.venv/bin/pip" install -r "$REPO_DIR/requirements.txt"
```

Python cần từ 3.11 trở lên. Đặt secret riêng trên server (không ghi secret vào Git):

```bash
sudo install -d -o root -g root -m 0750 /etc/project-docs
sudo sh -c 'umask 077; printf "APP_SECRET_KEY=%s\n" "$(openssl rand -hex 32)" > /etc/project-docs/project-docs.env'
sudo chmod 600 /etc/project-docs/project-docs.env
```

### Chạy tự động bằng systemd

Đảm bảo đang ở thư mục repository trong cùng terminal để `$REPO_DIR` còn giá trị. Tạo unit chạy Gunicorn bằng user `ubuntu` ngay tại repository:

```bash
sudo tee /etc/systemd/system/project-docs.service >/dev/null <<EOF
[Unit]
Description=Project Docs Flask application
After=network.target

[Service]
User=ubuntu
Group=ubuntu
WorkingDirectory=$REPO_DIR
EnvironmentFile=/etc/project-docs/project-docs.env
Environment=PYTHONUNBUFFERED=1
ExecStart=$REPO_DIR/.venv/bin/gunicorn --workers 2 --bind 127.0.0.1:8000 --access-logfile - --error-logfile - 'app:create_app()'
Restart=on-failure

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable --now project-docs
sudo systemctl status project-docs --no-pager
```

`EnvironmentFile` là bắt buộc; nếu thiếu file, systemd sẽ không khởi động service. Flask dev server trong `app.py` đã tắt debug và chỉ bind `127.0.0.1`; không dùng nó làm server production. Database SQLite được tạo tự động trong `instance/` khi khởi động.

### Cấu hình Nginx giới hạn đúng LAN

Thay `LAN_CIDR` bằng subnet đã xác định ở trên. Nginx kiểm tra nguồn truy cập, chỉ chuyển request từ CIDR được phép đến Gunicorn:

```bash
sudo tee /etc/nginx/sites-available/project-docs >/dev/null <<'EOF'
server {
    listen 80 default_server;
    server_name _;

    allow LAN_CIDR;
    deny all;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
EOF
```

Thay placeholder trong file và bật site:

```bash
sudo sed -i 's/LAN_CIDR/192.168.10.0\/24/' /etc/nginx/sites-available/project-docs
sudo ln -s /etc/nginx/sites-available/project-docs /etc/nginx/sites-enabled/project-docs
if [ -L /etc/nginx/sites-enabled/default ]; then
    sudo unlink /etc/nginx/sites-enabled/default
fi
sudo nginx -t
sudo systemctl reload nginx
```

Trong lệnh ví dụ trên, thay `192.168.10.0/24` bằng CIDR thật của bạn. Nếu symlink ứng dụng đã tồn tại, không tạo lại; kiểm tra nó trỏ đến `sites-available/project-docs`. Lệnh trên gỡ symlink site mặc định của Nginx nếu có; nếu một site khác đang dùng `default_server` trên port 80, gỡ/chỉnh cấu hình đó trước để tránh xung đột.

Nếu dùng UFW, cho phép SSH trước khi bật firewall để tránh mất kết nối quản trị; chỉ thêm HTTP từ đúng CIDR:

```bash
sudo ufw allow OpenSSH
sudo ufw allow from 192.168.10.0/24 to any port 80 proto tcp
sudo ufw status verbose
```

Thay CIDR mẫu bằng subnet thực. Kiểm tra các rule đang có và bảo đảm không có rule HTTP rộng hơn cho phép nguồn ngoài LAN; Nginx vẫn áp dụng `deny all` với mọi địa chỉ không thuộc CIDR. Không mở port `8000` ra LAN/Internet — Gunicorn chỉ nghe trên loopback.

### Kiểm tra truy cập và log

Trên server:

```bash
curl -I http://127.0.0.1:8000/
curl -I http://127.0.0.1/
sudo journalctl -u project-docs -n 100 --no-pager
```

Máy có IP nằm trong CIDR được phép truy cập `http://<IP-LAN-cua-server>/`; máy ngoài subnet phải nhận HTTP 403. Nên đặt DHCP reservation/IP tĩnh cho server. HTTP nội bộ không mã hóa lưu lượng; nếu dữ liệu cần bảo vệ, cấu hình HTTPS nội bộ.

### Cập nhật và sao lưu

Sau khi cập nhật code trong repository, cài lại dependencies nếu `requirements.txt` đổi rồi restart:

```bash
cd /duong/dan/toi/project-docs
git pull
.venv/bin/pip install -r requirements.txt
sudo systemctl restart project-docs
sudo systemctl status project-docs --no-pager
```

Sao lưu `instance/`, `storage/`, `config/` và `templates_word/` định kỳ; các thư mục này chứa database và dữ liệu được tạo/quản lý qua ứng dụng.
