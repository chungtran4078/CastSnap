# CastSnap

App desktop chụp frame từ video và phân loại theo nhân vật. Người dùng mở một thư mục project, mở video, nhập tên các nhân vật; mỗi nhân vật là một nút. Bấm nút nào thì frame tại thời điểm đó được lưu vào thư mục của nhân vật đó.

Trạng thái: đã có đủ chức năng của bản đầu tiên; mới chạy thử trên macOS. Cập nhật file này khi quyết định hoặc cấu trúc thay đổi.

## Công nghệ

- Python 3.12+, quản lý bằng `uv`
- PySide6 (Qt 6): giao diện và phát video (`QMediaPlayer`, backend FFmpeg)
- PyAV: giải mã frame từ file gốc khi chụp
- tomlkit: đọc/ghi `castsnap.toml`, giữ nguyên comment của người dùng
- pytest, pytest-qt, ruff
- PyInstaller để đóng gói

Phát triển trên macOS trước, nhưng code phải chạy được trên Windows và Linux.

## Lệnh

```bash
uv sync                  # cài thư viện
uv run castsnap          # chạy app
uv run pytest            # chạy test
uv run ruff check .      # lint
uv run ruff format .     # format
uv run pyinstaller --noconfirm castsnap.spec   # đóng gói vào dist/
```

## Cấu trúc

```
src/castsnap/
  app.py               # entry point
  core/                # KHÔNG import PySide6, test được độc lập
    project.py         # model và đọc/ghi castsnap.toml
    capture.py         # tìm frame theo PTS, nhảy frame, cắt vùng, lưu ảnh
    geometry.py        # quy đổi tọa độ cửa sổ <-> pixel video
    naming.py          # tên thư mục, tên file an toàn
    errors.py          # lỗi có sẵn thông báo tiếng Việt cho người dùng
  ui/
    main_window.py     # nối project, trình phát và hàng đợi chụp
    player.py          # QMediaPlayer và nhảy từng frame
    video_view.py      # hiển thị video và lớp chọn vùng
    timeline.py        # thanh tua, vạch màu cho mỗi ảnh đã chụp
    character_panel.py # sửa nhân vật, nút chụp, cài đặt chụp
    brand.py           # logo và chữ CastSnap trượt ra trên màn hình chào
    welcome.py, widgets.py, icons.py, theme.py
  assets/              # logo SVG: icon.svg, icon-small.svg (cho cỡ 32 px trở xuống)
  workers.py           # thread chụp ảnh và thread đọc video
packaging/
  build_icons.py       # tạo castsnap.icns và castsnap.ico từ SVG
tests/
  video_factory.py     # tạo video test, mỗi frame mang số thứ tự
```

## Điều đã kiểm chứng về Qt

- `QVideoFrame.startTime()` tính từ `start_time` của **container**, không phải của stream. `VideoSource` dùng cùng mốc này.
- `setPosition()` đúng đầu frame lại hiện frame trước đó, nên phải cộng 1 ms. Với fps thay đổi và file `.ts`, Qt còn tua lệch frame; vì vậy nhảy từng frame giải mã bằng PyAV rồi giữ hình trên `VideoView`.
- `QTest.qWait` giữ GIL làm thread nền chạy rất chậm; trong test dùng `qtbot.waitUntil`.
- Lỗi Python trong `paintEvent` làm app sập nếu `QPainter` chưa kết thúc; luôn vẽ trong `with QPainter(self)`.

## Giao diện

Khung app chỉ dùng xám trung tính để không làm sai cảm nhận màu của video. Màu chỉ có một nghĩa: nhân vật. Màu và cỡ chữ lấy từ `theme.py`.

Logo là hình người ghép từ các vạch trên dòng thời gian. Sửa SVG trong `assets/` xong phải chạy `uv run python packaging/build_icons.py`.

## Chức năng

Bản đầu tiên:
- Mở/tạo thư mục project; mở video; phát, dừng, tua
- Thêm, sửa, xóa nhân vật; bấm "Bắt đầu" thì hiện các nút chụp
- Chụp toàn khung hình hoặc theo vùng kéo chuột chọn
- Tự lưu cài đặt và khôi phục khi mở lại project
- Phím tắt 1-9 cho nhân vật, số ảnh đã chụp hiện trên nút
- Lùi/tiến từng frame, chỉnh tốc độ phát, bù trễ tay (`offset_ms`)
- Hoàn tác ảnh vừa chụp

Ngoài phạm vi: video DRM, bản điện thoại, nhận diện khuôn mặt tự động.

## Dữ liệu project

```
<thư mục project>/
  castsnap.toml
  Lan/tap01_00-12-34-200.png
  Minh/tap01_00-15-02-040.png
```

```toml
version = 1

[capture]
mode = "region"                  # "full" | "region"
region = [320, 180, 1280, 720]   # x, y, rộng, cao; pixel của video gốc
format = "png"                   # "png" | "jpg"
offset_ms = -150                 # âm = lấy frame sớm hơn lúc bấm

[video]
last_file = "tap01.mp4"
last_position_ms = 754200

[[characters]]
name = "Lan"       # tên hiển thị
folder = "Lan"     # tên thư mục đã làm sạch
hotkey = "1"
```

## Quy tắc bắt buộc

1. **Ảnh lấy từ video gốc.** Không chụp màn hình hay widget. Ảnh toàn khung phải đúng độ phân giải của video.
2. **Vùng chọn lưu theo pixel của video**, không theo cửa sổ. Khi quy đổi phải tính viền đen, tỉ lệ màn hình (HiDPI) và metadata xoay. Mở video có kích thước khác thì giới hạn vùng trong khung hình và báo cho người dùng.
3. **Lấy timestamp ngay khi bấm**, trước mọi xử lý khác. Ưu tiên timestamp của frame đang hiển thị hơn `player.position()`. Khi đang phát, thời điểm chụp = timestamp + `offset_ms`, không nhỏ hơn 0. Khi video dừng thì không cộng `offset_ms`, vì người dùng đã chọn đúng frame.
4. **Tìm frame theo PTS**: seek về keyframe trước đó rồi giải mã tới frame cuối cùng có PTS <= thời điểm chụp. Không tính bằng `số frame / fps` vì video có thể có fps thay đổi. Chú ý `start_time` của stream có thể khác 0.
5. **Không chặn luồng giao diện.** Giải mã và lưu ảnh chạy ở thread nền, có hàng đợi; bấm nhanh liên tiếp không được mất ảnh. Chỉ cập nhật widget qua signal.
6. **Không ghi đè ảnh, không lưu ảnh trùng.** Trùng tên file mà khác nội dung thì thêm `_2`, `_3`... Cùng frame, cùng vùng, cùng nhân vật (nội dung file giống hệt) thì không lưu thêm mà báo cho người dùng.
7. **Không tự xóa dữ liệu người dùng.** Xóa nhân vật thì giữ nguyên thư mục ảnh. Hoàn tác thì chuyển ảnh vào Thùng rác.
8. **Tên thư mục an toàn trên mọi hệ điều hành**: giữ tiếng Việt có dấu, chuẩn hóa Unicode NFC, thay ký tự `<>:"/\|?*`, bỏ dấu chấm/khoảng trắng ở cuối, tránh tên dành riêng của Windows (`CON`, `NUL`...). Hai nhân vật không được chung thư mục, so sánh không phân biệt hoa thường.
9. **Ghi `castsnap.toml` an toàn**: ghi file tạm rồi thay thế bằng `os.replace`. File lỗi cú pháp thì báo lỗi, không ghi đè. Bản đầu dùng tên `project.toml`; mở project cũ thì app tự đổi tên file đó.
10. **Đường dẫn video**: lưu tương đối, dùng dấu `/`, nếu video nằm trong project; ngược lại lưu tuyệt đối. Không tìm thấy video thì cho chọn lại.

## Quy ước code

- Có type hint; dùng `pathlib.Path`; đọc/ghi văn bản bằng UTF-8
- Tên biến, hàm, comment và commit message bằng tiếng Anh; giao diện bằng tiếng Việt
- Lỗi phải hiện cho người dùng bằng thông báo dễ hiểu, không nuốt exception
- Phím tắt chụp không được kích hoạt khi đang gõ trong ô nhập

## Kiểm thử

- Test logic trong `core/`: làm sạch tên, trùng tên, đọc/ghi TOML, quy đổi tọa độ, chọn frame theo timestamp
- Tạo video test ngắn bằng PyAV, mỗi frame mang dấu nhận biết riêng để kiểm tra chụp đúng frame. Không commit video thật
- Chạy `pytest` và `ruff check` trước khi coi là xong

## Đóng gói

PyInstaller không build chéo: bản nào phải build trên hệ điều hành đó. Khi cần nhiều nền tảng thì dùng GitHub Actions.
