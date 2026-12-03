# Claude Meter – khỉ ăn chuối theo dõi hạn mức Claude

Máy tính lấy số liệu hạn mức Claude, rồi phát một trang web qua wifi nhà.
iPad 1 mở trang đó để xem. Khi iPad tắt (hết pin), góc màn hình máy tính tự hiện một ô nhỏ
ghi % còn lại của phiên 5 giờ và của tuần.

## 1. Cài Python trên máy tính (chỉ làm một lần)

- **Windows:** tải ở https://www.python.org/downloads/ → chạy file cài,
  **nhớ tích ô "Add python.exe to PATH"** → Install.
- **macOS:** tải bản macOS ở https://www.python.org/downloads/ và cài.
  Nên dùng bản này: Python có sẵn trên Mac thường thiếu phần vẽ ô góc màn hình.

Không cần cài thêm thư viện nào.

## 2. Chọn nguồn dữ liệu

Mở file `claude_meter_config.json`. File này tự tạo ra sau lần chạy đầu tiên.

**Cách A – có dùng Claude Code (khuyên dùng):** không cần làm gì.
Chỉ cần máy tính đang đăng nhập Claude Code, app tự đọc đăng nhập đó.
Nếu báo "đăng nhập hết hạn": mở Claude Code, gõ một câu bất kỳ là xong.

**Cách B – chỉ dùng claude.ai trên web:**
1. Mở Chrome, vào claude.ai (đã đăng nhập) → bấm F12 → tab **Application**
   → **Cookies** → `https://claude.ai` → dòng **sessionKey** → chép giá trị.
2. Dán vào file config: `"session_key": "sk-ant-sid01-...."`, lưu lại, rồi chạy lại app.
3. ⚠️ sessionKey là chìa khoá đăng nhập tài khoản của bạn. Không gửi file config cho ai.
   Nếu bạn đăng xuất claude.ai thì phải lấy sessionKey mới.

## 3. Chạy app

- **Windows:** bấm đúp `chay_windows.bat`. Lần đầu Windows hỏi tường lửa: chọn **Allow**
  cho mạng **Private**.
- **macOS:** chuột phải `chay_mac.command` → **Open** → **Open**
  (chỉ lần đầu phải làm vậy, do macOS chặn file tải từ mạng).

Cửa sổ dòng lệnh sẽ hiện dòng: `Trên iPad mở Safari, gõ: http://192.168.x.x:8787`.
Ghi lại địa chỉ đó. Cũng có thể chuột phải vào ô góc màn hình để xem và chép địa chỉ.

## 4. Cài trên iPad 1

1. iPad và máy tính phải dùng **cùng một mạng wifi**.
2. Mở **Safari** → gõ địa chỉ ở bước 3 (ví dụ `http://192.168.1.23:8787`).
3. Bấm nút chia sẻ (ô vuông có mũi tên) → **Add to Home Screen** (Thêm vào MH chính).
   Từ giờ mở bằng icon chú khỉ để chạy toàn màn hình.
4. **Settings → General → Auto-Lock → Never** để màn hình không tự tắt. Cắm sạc khi để bàn.
5. Xoay ngang hay dọc đều được, trang tự đổi bố cục.

## 5. Ô góc màn hình máy tính

- Mặc định (`"widget": "auto"`): ô **tự hiện** khi iPad không mở trang quá 3 phút
  (iPad hết pin hoặc tắt), và **tự ẩn** khi iPad mở lại.
- Muốn luôn hiện: `"widget": "always"`. Không bao giờ hiện: `"off"`.
- Đổi góc: `"widget_corner"`: `top-right`, `top-left`, `bottom-right`, `bottom-left`.
- Kéo chuột để di chuyển ô. **Chuột phải** để mở menu: xem địa chỉ cho iPad,
  mở bản đầy đủ trên trình duyệt, làm mới, thoát.

## 6. Tự chạy khi bật máy (tuỳ chọn)

- **Windows:** bấm Win+R, gõ `shell:startup`, Enter. Tạo shortcut của
  `chay_an_windows.bat` vào thư mục vừa mở (bản này chạy ẩn, không có cửa sổ đen).
- **macOS:** System Settings → General → Login Items → bấm **+** → chọn `chay_mac.command`.

## Gặp lỗi?

- **iPad báo không mở được trang:** kiểm tra cùng wifi chưa, app trên máy tính còn chạy không,
  tường lửa đã cho phép chưa. Địa chỉ IP của máy tính có thể đổi sau khi khởi động lại router:
  xem lại địa chỉ ở cửa sổ dòng lệnh.
- **Dòng chữ đỏ trên đầu trang:** đó là lỗi lấy dữ liệu. Đọc nội dung lỗi rồi xem lại bước 2.
- **Muốn thử giao diện khi chưa có dữ liệu:** chạy `python claude_meter.py --demo`.
  Số chuối sẽ tự giảm dần để bạn xem đủ các trạng thái của chú khỉ.

Lưu ý: app đọc số liệu từ địa chỉ nội bộ mà claude.ai và Claude Code đang dùng.
Đây không phải API công khai, nên Anthropic có thể thay đổi bất cứ lúc nào.
Nếu app ngừng chạy vì lý do này thì phải sửa code cho khớp.
