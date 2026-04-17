# SheetStream — CloudStream plugin

Một addon CloudStream cho phép bạn dùng bất kỳ Google Sheet công khai nào làm
kho phim. Plugin gọi sang backend Python (xem `../backend`) để đọc sheet và
resolve link Fshare thành URL phát trực tiếp.

## Cấu hình runtime

Cấu hình (plugin chỉ dùng được class `BasePlugin` trên classpath compile, không có nút
bánh răng trong Extensions như app `Plugin`):

- **Cách 1 (khuyến nghị):** Trên màn hình **Tìm kiếm** của CloudStream, gõ **`!sheetstream`**
  (Enter) — hộp thoại sẽ mở để nhập Backend URL và Google Sheet URL.
- **Cách 2:** Nếu bạn dùng **Clone site / override** của provider và app có trường
  *credentials*, có thể đặt **chỉ URL Google Sheet** vào `storedCredentials`; backend vẫn
  lấy từ prefs hoặc mặc định như dưới.

Sau khi lưu, điền:

- **Backend URL**: URL nơi backend Python đang chạy. Vài ví dụ:
  - Emulator Android → máy dev: `http://10.0.2.2:8000`
  - LAN: `http://192.168.1.10:8000`
  - Sau khi deploy Render: `https://sheetstream-xxxx.onrender.com`
- **Google Sheet URL**: URL đầy đủ hoặc chỉ phần ID của sheet bạn muốn dùng.

Sau khi lưu, quay về trang chủ CloudStream — mỗi tab trong workbook sẽ hiện
thành một danh mục riêng (VD: "Phim BluRay 1080p", "Phim 4K", "Phim Bộ"…).

## Build plugin .cs3

### Yêu cầu
- JDK 17 (`winget install Microsoft.OpenJDK.17` hoặc `choco install temurin17`)
- Android SDK (Android Studio đã cài là đủ, hoặc set `ANDROID_HOME`)

Wrapper đã sẵn — bạn KHÔNG cần cài Gradle riêng.

### Build
Trên Windows (PowerShell hoặc CMD trong thư mục `plugin`):
```bat
gradlew.bat make
gradlew.bat makePluginsJson
```

Trên Linux/macOS:
```bash
chmod +x gradlew
./gradlew make
./gradlew makePluginsJson
```

File `.cs3` sẽ nằm ở `SheetStream/build/SheetStream.cs3`. File này là cái bạn
sideload thủ công, hoặc đặt lên GitHub Releases / Pages để CloudStream tải.

> Lần đầu Gradle sẽ tải Gradle 8.10 + Android SDK components, mất vài phút.
> Nếu báo `SDK location not found`, tạo file `local.properties` trong
> `plugin/` với nội dung `sdk.dir=C:\\Users\\<bạn>\\AppData\\Local\\Android\\Sdk`.

## Phân phối qua Repository (khuyến nghị)

CloudStream cho phép người dùng thêm một URL JSON để tự cài/cập nhật plugin.

1. Push repo này lên GitHub (cả `plugin/` và file workflow ở gốc repo
   `.github/workflows/build.yml`).
2. GitHub Action `build.yml` sẽ tự build và push `*.cs3` + `plugins.json`
   sang nhánh `builds`.
3. URL repository cho CloudStream sẽ là:
   ```
   https://raw.githubusercontent.com/<user>/<repo>/builds/plugins.json
   ```
4. Trong CloudStream → Extensions → **+** → paste URL trên.

## Cấu trúc mã

```
plugin/
├── build.gradle.kts          # CloudStream gradle convention
├── settings.gradle.kts
└── SheetStream/
    ├── build.gradle.kts      # Thông tin plugin + namespace
    └── src/main/kotlin/com/sheetstream/
        ├── SheetStreamPlugin.kt    # Entry point, @CloudstreamPlugin
        ├── SheetStreamProvider.kt  # MainAPI: mainPage/search/load/loadLinks
        └── SheetStreamSettings.kt  # Dialog nhập backend URL + sheet URL
```

## Cách hoạt động

1. **Home**: plugin gọi `GET /tabs?sheet=...` → mỗi tab trong workbook thành 1
   hàng `HomePageList`; rồi `GET /catalog?sheet=...&tab=<gid>&limit=50` để lấy
   phim đầu mỗi danh mục.
2. **Search**: `GET /catalog?sheet=...&q=<query>`.
3. **Load** (khi người dùng chọn 1 phim): `GET /movie?sheet=...&id=<row_id>`
   → metadata + danh sách file bên trong folder Fshare. Nếu chỉ 1 file thì
   coi là `Movie`, nhiều file thì coi là `TvSeries` với mỗi file = 1 tập.
4. **loadLinks** (khi bấm Play): `GET /resolve?code=<FSHARE_CODE>` → URL trực
   tiếp (thường là `download803.fshare.vn/...`); plugin trả về 1 `ExtractorLink`
   với Referer `https://www.fshare.vn/` để ExoPlayer phát.
