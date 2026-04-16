// Use the Cloudstream Gradle convention plugin, which applies com.android.library
// + kotlin-android and wires up the Cloudstream SDK automatically.
plugins {
    id("com.lagradost.cloudstream3.gradle")
}

cloudstream {
    // Plugin metadata shown inside the CloudStream app.
    authors = listOf("SheetStream")
    language = "vi"
    description = "Catalog from any Google Sheet with Fshare links, resolved by your Python backend."

    /**
     * status:
     * 0 -> Down
     * 1 -> Ok
     * 2 -> Slow
     * 3 -> Beta only
     */
    status = 1

    tvTypes = listOf("Movie", "TvSeries")
    iconUrl =
        "https://raw.githubusercontent.com/recloudstream/cloudstream/master/app/src/main/ic_launcher-playstore.png"
}

android {
    namespace = "com.sheetstream"

    defaultConfig {
        minSdk = 21
        targetSdk = 34
    }

    buildFeatures {
        buildConfig = false
    }
}
