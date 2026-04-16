# SheetStream — Backend

Python backend that turns any public Google Sheet of Fshare links into a
JSON movie catalog, consumed by the CloudStream provider in `../plugin`.

## Chạy thử local

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate          # Windows PowerShell
# source .venv/bin/activate      # Linux/macOS
pip install -r requirements.txt

uvicorn app.main:app --reload --port 8000
```

Mở thử:
```
http://127.0.0.1:8000/healthz
http://127.0.0.1:8000/tabs?sheet=https://docs.google.com/spreadsheets/d/1VayeOn2LK8aUOJvAFguh48LLf0y7xv11y0FeQMcKuNE/edit
http://127.0.0.1:8000/catalog?sheet=1VayeOn2LK8aUOJvAFguh48LLf0y7xv11y0FeQMcKuNE&limit=20
http://127.0.0.1:8000/resolve?code=OJCV3J6Y37IN
```

## Yêu cầu với Google Sheet

1. Sheet phải được chia sẻ công khai (Anyone with the link → Viewer), hoặc
   đã `File → Share → Publish to web`.
2. Mỗi tab là một danh mục (VD "Phim lẻ 2025", "Phim bộ", "IPTV"...).
3. Có một hàng header với các tên cột, backend tự nhận diện theo từ khóa:
   - Tên phim: `title`, `name`, `ten`, `ten phim`, `tiêu đề`, ...
   - Link: `link`, `url`, `fshare`, `nguồn`, ...
   - Poster: `poster`, `image`, `thumb`, `anh`, `hình`, ...
   - Mô tả: `description`, `desc`, `pilot`, `nội dung`, ...
   - Năm (optional): `year`, `năm`
   - Loại (optional): `type` = `movie` | `series`
   - Season/Episode/Genre (optional)
4. Cột Link chấp nhận: Fshare `/file/<code>` và `/folder/<code>`.

> Nếu sheet không có header, backend sẽ fallback về thứ tự:
> `col A = title`, `col B = link`, `col C = poster`, `col D = description`.

## Endpoints

| Method | Path | Mô tả |
|---|---|---|
| GET | `/healthz` | Kiểm tra service sống |
| GET | `/tabs?sheet=...` | Liệt kê các tab trong workbook |
| GET | `/catalog?sheet=...&tab=<gid?>&q=<query?>&limit=200&offset=0` | Duyệt danh mục |
| GET | `/movie?sheet=...&id=<row_id>` | Chi tiết + danh sách file (chưa resolve) |
| GET | `/episodes?sheet=...&id=<row_id>` | Resolve tất cả file trong folder thành URL phát trực tiếp |
| GET | `/resolve?code=<FSHARE_CODE>` | Resolve 1 mã Fshare thành URL phát |

## Deploy miễn phí

### Render.com (đơn giản nhất)
1. Push thư mục `backend/` lên GitHub.
2. Vào https://dashboard.render.com → `New → Blueprint` → chọn repo.
3. Render sẽ đọc `render.yaml` và tạo service Docker miễn phí.
4. Sau khi deploy xong, bạn có URL dạng `https://sheetstream-xxxx.onrender.com`.
   Dùng URL này để cấu hình trong plugin CloudStream.

### Railway / Fly.io / VPS bất kỳ
Dùng `Dockerfile` sẵn có:
```bash
docker build -t sheetstream .
docker run -p 8000:8000 sheetstream
```

## Biến môi trường

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `PORT` | `8000` | Cổng HTTP |
| `SHEET_TTL` | `600` | Cache danh sách phim (giây) |
| `FOLDER_TTL` | `1800` | Cache nội dung folder Fshare (giây) |
| `STREAM_TTL` | `1800` | Cache URL phát đã resolve (giây) |
| `FSHARE_GETLINK` | `http://fspoint.shop:8305/getlink` | Endpoint proxy (fallback) |
| `FSHARE_EMAIL` | — | Email tài khoản Fshare (bật native resolver) |
| `FSHARE_PASSWORD` | — | Mật khẩu tài khoản Fshare (bật native resolver) |

## Hai chế độ resolve

Backend có 2 cách lấy link trực tiếp từ Fshare:

1. **Native** (khuyến nghị) — dùng API chính thức `api.fshare.vn`.
   - Bật bằng cách đặt `FSHARE_EMAIL` + `FSHARE_PASSWORD`.
   - Không cần dịch vụ proxy; ổn định hơn, tốc độ cao hơn.
   - Yêu cầu tài khoản Fshare VIP để download tốc độ cao.
   - Được triển khai ở `app/fshare_native.py`, bọc lại client đồng bộ
     `app/fshare_api3.py`.
2. **Proxy** (mặc định) — gọi `http://fspoint.shop:8305/getlink?id=<code>`.
   - Không cần credentials.
   - Phụ thuộc bên thứ ba, có thể offline bất kỳ lúc nào.

Tự động chọn native khi cả 2 biến môi trường `FSHARE_EMAIL` và
`FSHARE_PASSWORD` đều được set, ngược lại fallback về proxy.
Kiểm tra đang chạy mode nào qua `GET /healthz`.
