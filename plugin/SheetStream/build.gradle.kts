// Integer plugin version shown in CloudStream.
version = 1

cloudstream {
    authors = listOf("SheetStream")
    language = "vi"
    description =
        "Catalog from any Google Sheet with Fshare links, resolved by your Python backend."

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
