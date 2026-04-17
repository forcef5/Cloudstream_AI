# SheetStream — Google Sheet as a CloudStream movie catalog

End-to-end setup gồm 2 phần:

```
┌─────────────────────┐       HTTP JSON        ┌─────────────────────────────┐
│ Google Sheet công   │──────────────────────▶│  Python FastAPI backend      │
│ khai (nhiều tab)    │ đọc CSV + scrape Fshare│  (./backend)                 │
│  - Tên, Link, Poster│                       │  - /tabs /catalog /movie     │
│  - Link Fshare file │                       │  - /resolve (fspoint.shop)   │
│    hoặc folder      │                       └────────────┬────────────────┘
└─────────────────────┘                                    │ JSON
                                                           ▼
                                              ┌────────────────────────────┐
                                              │ CloudStream Android app    │
                                              │  + plugin SheetStream.cs3  │
                                              │  (./plugin)                │
                                              └────────────────────────────┘
```

## Tại sao cần backend Python?

CloudStream chỉ load được extension viết bằng Kotlin. Backend Python giúp:

- Đọc Google Sheet đa tab, auto-detect tên cột (title/link/poster/...).
- Phân biệt Fshare `/file/` vs `/folder/` và liệt kê file bên trong.
- Resolve mã Fshare thành URL MKV/MP4 phát trực tiếp. Có **2 chế độ**:
  - **Native** (khuyến nghị): login bằng tài khoản Fshare qua API chính thức
    `api.fshare.vn`. Bật bằng cách đặt env `FSHARE_EMAIL` + `FSHARE_PASSWORD`.
  - **Proxy** (fallback): gọi `http://fspoint.shop:8305/getlink`.
- Cache kết quả để không hammer Google/Fshare mỗi lần mở phim.

Kotlin plugin nhờ vậy chỉ còn khoảng 250 dòng và cực kỳ nhẹ.

## Bắt đầu nhanh

### 1. Chạy backend (local để thử)
```bash
cd backend
python -m venv .venv
.venv\Scripts\activate           # Windows
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```
Mở `http://127.0.0.1:8000/healthz` để chắc backend sống.

### 2. Deploy backend lên internet (để Android truy cập được)
Cách đơn giản: Render.com
1. Push thư mục `backend/` lên GitHub.
2. Vào https://dashboard.render.com → New → Blueprint → chọn repo → Apply.
3. Đợi vài phút, bạn có URL dạng `https://sheetstream-xxxx.onrender.com`.

Có sẵn `backend/Dockerfile` và `backend/render.yaml` — chi tiết trong
`backend/README.md`.

### 3. Build plugin CloudStream (.cs3)
```bash
cd plugin
gradle wrapper --gradle-version 8.10   # chỉ lần đầu
./gradlew make
```
File xuất ra: `plugin/SheetStream/build/SheetStream.cs3`.

Hoặc dùng GitHub Actions (`.github/workflows/build.yml` ở **gốc repo**) để tự
build mỗi khi push lên `main`/`master`.

### 4. Cài plugin vào CloudStream

**Cách A (repository — khuyến nghị).** Sau khi bật Action build, nhánh
`builds` sẽ có `plugins.json`. Trong CloudStream:
- Extensions → **+** → paste URL:
  `https://raw.githubusercontent.com/<user>/<repo>/builds/plugins.json`
- Cài `SheetStream`.

**Cách B (sideload).** Copy `SheetStream.cs3` vào thẻ nhớ, trong CloudStream
vào Extensions → long press → Install from file.

### 5. Cấu hình trong CloudStream
Trên màn hình **Tìm kiếm**, gõ **`!sheetstream`** để mở hộp thoại cấu hình (extension
dùng `BasePlugin`, không có nút Settings trong Extensions). Nhập:
- **Backend URL**: URL backend bạn deploy ở bước 2.
- **Google Sheet URL**: URL sheet công khai bạn muốn dùng.

Quay về trang chủ CloudStream — mỗi tab trong workbook sẽ thành 1 danh mục.

## Cấu trúc repo

```
.
├── .github/workflows/build.yml  # CI: build .cs3 + publish nhánh builds
├── backend/                     # Python FastAPI
│   ├── app/
│   │   ├── main.py              # HTTP endpoints
│   │   ├── sheet.py             # Google Sheet reader (multi-tab, CSV)
│   │   ├── fshare.py            # Fshare proxy resolver (fspoint.shop)
│   │   ├── fshare_native.py     # Async wrapper cho API chính thức
│   │   └── fshare_api3.py       # Sync client (login + getlink + folder)
│   ├── Dockerfile
│   ├── render.yaml              # Render.com Blueprint
│   ├── requirements.txt
│   └── README.md
└── plugin/                      # CloudStream Kotlin plugin (Gradle project)
    ├── build.gradle.kts
    ├── settings.gradle.kts
    ├── SheetStream/
    │   ├── build.gradle.kts
    │   └── src/main/
    │       ├── AndroidManifest.xml
    │       └── kotlin/com/sheetstream/
    │           ├── SheetStreamPlugin.kt
    │           ├── SheetStreamProvider.kt
    │           └── SheetStreamSettings.kt
    └── README.md
```

## Yêu cầu với Google Sheet

1. Chia sẻ công khai: `Anyone with the link → Viewer` (hoặc Publish to web).
2. Mỗi tab = 1 danh mục.
3. Có 1 hàng header với các cột. Backend nhận diện theo từ khóa (chi tiết
   trong `backend/README.md`). Tối thiểu phải có cột `title`/`name` và cột
   `link`/`url`/`fshare` chứa Fshare URL.
4. Sheet mẫu hoạt động tốt:
   `https://docs.google.com/spreadsheets/d/1VayeOn2LK8aUOJvAFguh48LLf0y7xv11y0FeQMcKuNE`

## FAQ

**Có thể viết plugin CloudStream bằng Python không?**
Không. CloudStream chạy trên Android và chỉ load được JVM bytecode, nên
plugin phải là Kotlin/Java. Nhưng bạn vẫn có thể dùng Python bằng cách tách
backend ra (đây chính là cách dự án này làm).

**Thay `fspoint.shop:8305` bằng service khác được không?**
Được. Set env `FSHARE_GETLINK=https://your-resolver.example/api` trước khi
chạy backend. Yêu cầu service trả JSON dạng `{"URL": "...", "Name": "..."}`.

**Sheet của tôi cần login mới xem được?**
Plugin chỉ hỗ trợ sheet công khai. Nếu cần private, bạn phải mở rộng
`backend/app/sheet.py` dùng Google Sheets API + OAuth service account.
