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

| Phím | Việc |
| --- | --- |
| `1`-`9` | Chụp cho nhân vật |
| `Space` | Phát, dừng |
| `,` `.` | Lùi, tiến một frame |
| `←` `→` | Lùi, tiến 5 giây |
| `[` `]` | Phát chậm hơn, nhanh hơn |
| `M` | Tắt, bật tiếng |
| `Ctrl+Z` (`Cmd+Z`) | Chuyển ảnh vừa chụp vào Thùng rác |

**Bù trễ** cộng vào mọi lần chụp, kể cả khi video đang dừng. Số âm lấy frame sớm hơn lúc bấm.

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
