# CastSnap

App desktop chụp frame từ video và xếp sẵn vào thư mục của từng nhân vật.

## Chạy

Cần [uv](https://docs.astral.sh/uv/). Trong thư mục này:

```bash
uv sync
uv run castsnap
```

## Dùng

1. Chọn thư mục project. Thư mục chưa có project sẽ được tạo mới.
2. Mở video, nhập tên các nhân vật, rồi bấm **Bắt đầu**.
3. Bấm nút của nhân vật, hoặc phím 1-9, để lưu frame đang hiển thị.

Mỗi vạch màu trên dòng thời gian là một ảnh đã chụp, mỗi nhân vật một hàng.

Bấm lại cùng một frame cho cùng một nhân vật thì app không lưu thêm ảnh trùng. Đổi vùng chụp hoặc chọn nhân vật khác thì vẫn lưu.

| Phím | Việc |
| --- | --- |
| `1`-`9` | Chụp cho nhân vật |
| `Space` | Phát, dừng |
| `,` `.` | Lùi, tiến một frame |
| `←` `→` | Lùi, tiến 5 giây |
| `[` `]` | Phát chậm hơn, nhanh hơn |
| `M` | Tắt, bật tiếng |
| `Ctrl+Z` (`Cmd+Z`) | Chuyển ảnh vừa chụp vào Thùng rác |

**Bù trễ** chỉ áp dụng khi video đang phát. Số âm lấy frame sớm hơn lúc bấm. Khi video dừng, ảnh lưu đúng frame đang hiển thị.

## Khung riêng cho từng nhân vật

Trong danh sách nhân vật, bấm biểu tượng cắt khung rồi kéo chuột trên video. Nhân vật có khung riêng luôn được chụp theo khung đó; nhân vật khác dùng phạm vi chung. Bấm `Esc` khi vẽ xong.

## Tự động chụp

Ở mục **Tự chụp**, chọn **Mỗi frame** hoặc **Theo giây** (ví dụ mỗi 500 ms). Sau đó chỉ cần bấm phát: app tự chụp cho mọi nhân vật đang bật biểu tượng tự chụp. Dừng video thì ngừng chụp, phát lại thì chụp tiếp. Hoàn tác sẽ gỡ toàn bộ ảnh của lần phát gần nhất.

Chụp mỗi frame tốn nhiều ổ đĩa: video 1080p lưu PNG toàn khung có thể tới vài GB mỗi phút. Dùng khung riêng hoặc JPG để giảm.

## Ngôn ngữ

Tiếng Anh, Việt, Nga, Nhật và Trung giản thể. Đổi ở góc trên màn hình chào hoặc trong menu **Ngôn ngữ**.

## Phát triển

```bash
uv run pytest
uv run ruff check .
```

## Đóng gói

Chạy trên chính hệ điều hành cần đóng gói; kết quả nằm trong `dist/`.

```bash
uv run pyinstaller --noconfirm castsnap.spec
```

GitHub Actions tự đóng gói cho macOS (chip Apple), Windows và Linux. Để phát hành, sửa số phiên bản trong `src/castsnap/__init__.py`, commit, rồi gắn tag trùng số đó:

```bash
git tag v0.1.0
```

```bash
git push origin v0.1.0
```

Khi chạy xong, bản phát hành nằm ở dạng nháp trong mục Releases để kiểm tra trước khi công bố.
