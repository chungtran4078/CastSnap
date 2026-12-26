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
  i18n.py              # tr(), chọn ngôn ngữ; không import PySide6
  locales/*.json       # câu chữ: en, vi, ru, ja, zh
  core/                # KHÔNG import PySide6, test được độc lập
    project.py         # model và đọc/ghi castsnap.toml
    capture.py         # tìm frame theo PTS, nhảy frame, quét frame để tự chụp, cắt vùng, lưu ảnh
    geometry.py        # quy đổi tọa độ cửa sổ <-> pixel video
    naming.py          # tên thư mục, tên file an toàn
    errors.py          # lỗi có sẵn thông báo cho người dùng
  ui/
    main_window.py     # nối project, trình phát và hàng đợi chụp
    player.py          # QMediaPlayer và nhảy từng frame
    video_view.py      # hiển thị video và lớp chọn vùng
    timeline.py        # thanh tua, vạch màu cho mỗi ảnh đã chụp
    character_panel.py # sửa nhân vật, nút chụp, cài đặt chụp
    auto_capture.py    # theo dõi phát/dừng/tua để ra lệnh tự chụp
    language.py        # đổi ngôn ngữ khi app đang chạy
    brand.py           # logo và chữ CastSnap trượt ra trên màn hình chào
    footer.py          # bản quyền, phiên bản, link GitHub và ủng hộ; hiện ở mọi trang
    welcome.py, widgets.py, icons.py, theme.py
  assets/              # logo SVG: icon.svg, icon-small.svg (cho cỡ 32 px trở xuống)
  workers.py           # thread chụp ảnh và thread đọc video
  auto_saver.py        # thread tự chụp: một luồng giải mã, vài luồng lưu
  capture_queue.py     # hàng đợi chụp phía giao diện, hoàn tác
packaging/
  build_icons.py       # tạo castsnap.icns và castsnap.ico từ SVG
  smoke_test.py        # mở app đã đóng gói để chắc là không thiếu file
tests/
  video_factory.py     # tạo video test, mỗi frame mang số thứ tự
  window_tools.py      # thao tác dùng chung khi test cửa sổ
```

## Điều đã kiểm chứng về Qt

- `QVideoFrame.startTime()` tính từ `start_time` của **container**, không phải của stream. `VideoSource` dùng cùng mốc này.
- `setPosition()` đúng đầu frame lại hiện frame trước đó, nên phải cộng 1 ms. Với fps thay đổi và file `.ts`, Qt còn tua lệch frame; vì vậy nhảy từng frame giải mã bằng PyAV rồi giữ hình trên `VideoView`.
- `QTest.qWait` giữ GIL làm thread nền chạy rất chậm; trong test dùng `qtbot.waitUntil`.
- PySide6 hủy đối tượng do một đối tượng tạm trả về: `styleHints().accessibility().x()` báo lỗi, phải giữ `styleHints()` trong biến.
- Khi nhận `frame_shown`, `VideoView.shown_us` vẫn là frame trước vì frame mới chưa vẽ. Máy chậm bỏ frame thì hai mốc cách nhau xa; tự chụp phải dùng thời gian trong signal.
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
- Khung chụp riêng cho từng nhân vật; không có thì dùng phạm vi chung
- Tự động chụp khi phát video: mọi frame hoặc theo khoảng thời gian; dừng video thì ngừng, phát lại thì tiếp tục
- Giao diện tiếng Anh, Việt, Nga, Nhật, Trung (giản thể), đổi được khi đang chạy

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
auto = "interval"                # "off" | "frame" | "interval"
auto_interval_ms = 500

[video]
last_file = "tap01.mp4"
last_position_ms = 754200

[[characters]]
name = "Lan"       # tên hiển thị
folder = "Lan"     # tên thư mục đã làm sạch
hotkey = "1"
auto = true                      # có tham gia tự chụp không; thiếu = true
region = [320, 180, 400, 600]    # khung riêng; thiếu = dùng phạm vi chung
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
11. **Tự chụp không được sót frame.** Frame lấy bằng cách giải mã tuần tự từ file, không dựa vào frame mà trình phát hiển thị. Mốc thời gian tính từ đầu video, nên phát lại cùng một đoạn sẽ chọn đúng các frame cũ và không sinh ảnh trùng. Không áp dụng `offset_ms`. Một lần phát (tới khi dừng hoặc tua) là một bước hoàn tác.

## Quy ước code

- Có type hint; dùng `pathlib.Path`; đọc/ghi văn bản bằng UTF-8
- Tên biến, hàm, comment và commit message bằng tiếng Anh; câu chữ giao diện lấy qua `tr()`, không viết thẳng trong code. Thêm câu mới thì thêm vào cả 5 file trong `locales/`; test sẽ báo nếu thiếu hoặc thừa
- Lỗi phải hiện cho người dùng bằng thông báo dễ hiểu, không nuốt exception
- Phím tắt chụp không được kích hoạt khi đang gõ trong ô nhập

## Kiểm thử

- Test logic trong `core/`: làm sạch tên, trùng tên, đọc/ghi TOML, quy đổi tọa độ, chọn frame theo timestamp
- Tạo video test ngắn bằng PyAV, mỗi frame mang dấu nhận biết riêng để kiểm tra chụp đúng frame. Không commit video thật
- Chạy `pytest` và `ruff check` trước khi coi là xong

## Đóng gói

PyInstaller không build chéo: bản nào phải build trên đúng hệ điều hành và loại chip đó. `.github/workflows/ci.yml` lo việc này:

- Push lên `main` và pull request: lint, rồi trên từng máy (macOS ARM và Intel, Windows x64, Linux x64 và ARM) chạy test, đóng gói và mở thử app. File đóng gói tải được ở trang của lần chạy trong 14 ngày.
- Tag `v*`: làm như trên rồi tạo bản phát hành **nháp** trên GitHub Releases.
- Mỗi máy là một job độc lập, vì GitHub có lúc thiếu máy macOS và hủy job sau 15 phút chờ. Khi đó chỉ cần chạy lại job bị hủy.

`castsnap.spec` bỏ các phần của Qt mà app không dùng (Qt Quick/QML, Qt PDF, bàn phím ảo, bản dịch của Qt) để bản đóng gói nhẹ hơn. Nếu sau này dùng tới phần nào thì xóa nó khỏi `UNUSED`.

Số phiên bản chỉ nằm ở `src/castsnap/__init__.py`; tag phải khớp với nó (`0.2.0` thì tag là `v0.2.0`). Action được ghim theo SHA; khi nâng cấp thì sửa cả SHA lẫn chú thích phiên bản. App chưa ký, nên macOS và Windows sẽ cảnh báo khi mở lần đầu.
