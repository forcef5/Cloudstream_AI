package com.sheetstream

import android.content.Context
import android.content.SharedPreferences
import android.os.Handler
import android.os.Looper
import com.lagradost.api.getContext
import com.fasterxml.jackson.annotation.JsonProperty
import com.lagradost.cloudstream3.HomePageList
import com.lagradost.cloudstream3.HomePageResponse
import com.lagradost.cloudstream3.LoadResponse
import com.lagradost.cloudstream3.MainAPI
import com.lagradost.cloudstream3.MainPageRequest
import com.lagradost.cloudstream3.SearchResponse
import com.lagradost.cloudstream3.SubtitleFile
import com.lagradost.cloudstream3.TvType
import com.lagradost.cloudstream3.app
import com.lagradost.cloudstream3.mvvm.logError
import com.lagradost.cloudstream3.newEpisode
import com.lagradost.cloudstream3.newHomePageResponse
import com.lagradost.cloudstream3.newMovieLoadResponse
import com.lagradost.cloudstream3.newMovieSearchResponse
import com.lagradost.cloudstream3.newTvSeriesLoadResponse
import com.lagradost.cloudstream3.utils.AppUtils.parseJson
import com.lagradost.cloudstream3.utils.ExtractorLink
import com.lagradost.cloudstream3.utils.ExtractorLinkType
import com.lagradost.cloudstream3.utils.Qualities
import com.lagradost.cloudstream3.utils.newExtractorLink
import java.net.URLEncoder

/**
 * CloudStream provider that reads movies from a user-supplied Google Sheet
 * through our Python backend. Both the backend URL and the sheet URL are
 * configurable at runtime: search **`!sheetstream`** in the app to open the settings
 * dialog, or set **Clone site** credentials / [storedCredentials] for the sheet URL
 * (see README).
 */
class SheetStreamProvider : MainAPI() {

    private fun prefs(): SharedPreferences {
        val ctx = getContext() as? Context
            ?: throw RuntimeException(
                "Chưa có context ứng dụng. Mở lại CloudStream rồi thử lại.",
            )
        return ctx.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
    }

    override var name = "SheetStream"
    override val hasMainPage = true
    override val hasQuickSearch = false
    override val hasDownloadSupport = true
    override val supportedTypes = setOf(TvType.Movie, TvType.TvSeries)
    override var lang = "vi"

    override var mainUrl: String
        get() = try {
            prefs().getString(PREF_BACKEND_URL, DEFAULT_BACKEND).orEmpty().trimEnd('/')
        } catch (_: Throwable) {
            DEFAULT_BACKEND.trimEnd('/')
        }
        set(value) {
            runCatching {
                prefs().edit().putString(PREF_BACKEND_URL, value.trim().trimEnd('/')).apply()
            }
        }

    private val sheetUrl: String
        get() {
            val fromClone = storedCredentials?.trim().orEmpty()
            if (fromClone.isNotBlank()) return fromClone
            return runCatching {
                prefs().getString(PREF_SHEET_URL, "").orEmpty().trim()
            }.getOrDefault("")
        }

    // -------- Home page: one HomePageList per tab in the sheet --------
    // We don't pre-declare mainPage entries because we discover tabs at
    // runtime by asking the backend.

    override suspend fun getMainPage(
        page: Int,
        request: MainPageRequest,
    ): HomePageResponse {
        if (sheetUrl.isBlank()) {
            throw RuntimeException(
                "SheetStream chưa được cấu hình. Mở Extensions → SheetStream → Settings để nhập URL.",
            )
        }

        val tabs = listTabs()
        val items = tabs.map { tab ->
            val cat = catalog(tab.gid, limit = 50, offset = 0)
            HomePageList(
                name = tab.title,
                list = cat.items.map { it.toSearchResponse(this.name) },
                isHorizontalImages = false,
            )
        }
        return newHomePageResponse(items, hasNext = false)
    }

    // -------- Search --------

    override suspend fun search(query: String): List<SearchResponse>? {
        if (query.trim().equals(SETTINGS_SEARCH_TOKEN, ignoreCase = true)) {
            val ctx = getContext() as? Context
            if (ctx != null) {
                Handler(Looper.getMainLooper()).post {
                    runCatching { SheetStreamSettings.show(ctx, prefs()) }
                }
            }
            return emptyList()
        }
        if (sheetUrl.isBlank()) return emptyList()
        val cat = catalog(tab = null, q = query, limit = 200, offset = 0)
        return cat.items.map { it.toSearchResponse(this.name) }
    }

    // -------- Load: metadata page for a single movie/series --------

    override suspend fun load(url: String): LoadResponse? {
        // `url` here is the row id we stored in SearchResponse.url
        val id = url.substringAfterLast('/')
        val movie = fetchJson<MovieDetail>(
            "$mainUrl/movie?sheet=${sheetUrl.enc()}&id=${id.enc()}",
        ) ?: return null

        val posterUrl = movie.poster
        val year = movie.year
        val plot = movie.description
        val altTitles = listOfNotNull(movie.originalTitle)
        val isSeries = (movie.type == "series") || movie.files.size > 1

        return if (isSeries) {
            val episodes = movie.files.mapIndexed { idx, f ->
                newEpisode("ep://${movie.id}/${f.code}") {
                    this.name = f.name ?: "Tập ${idx + 1}"
                    this.episode = idx + 1
                    this.posterUrl = posterUrl
                }
            }
            newTvSeriesLoadResponse(movie.title, url, TvType.TvSeries, episodes) {
                this.posterUrl = posterUrl
                this.year = year
                this.plot = plot
                this.tags = movie.genre ?: emptyList()
                if (altTitles.isNotEmpty()) this.backgroundPosterUrl = posterUrl
            }
        } else {
            val singleCode = movie.files.firstOrNull()?.code
                ?: return null
            newMovieLoadResponse(movie.title, url, TvType.Movie, "ep://${movie.id}/$singleCode") {
                this.posterUrl = posterUrl
                this.year = year
                this.plot = plot
                this.tags = movie.genre ?: emptyList()
            }
        }
    }

    // -------- loadLinks: resolve the fshare file code to a direct URL --------

    override suspend fun loadLinks(
        data: String,
        isCasting: Boolean,
        subtitleCallback: (SubtitleFile) -> Unit,
        callback: (ExtractorLink) -> Unit,
    ): Boolean {
        // data is "ep://<movieId>/<fshareCode>"
        val code = data.substringAfterLast('/').ifEmpty { return false }
        val endpoint = "$mainUrl/resolve?code=${code.enc()}"
        val resolved = fetchJson<ResolveResult>(endpoint) ?: return false
        val direct = resolved.url ?: return false

        callback(
            newExtractorLink(
                source = this.name,
                name = resolved.filename ?: this.name,
                url = direct,
                type = if (direct.contains(".m3u8")) ExtractorLinkType.M3U8 else ExtractorLinkType.VIDEO,
            ) {
                this.referer = "https://www.fshare.vn/"
                this.quality = guessQuality(resolved.filename ?: "")
            }
        )
        return true
    }

    // -------- Helpers --------

    private suspend inline fun <reified T> fetchJson(url: String): T? {
        return try {
            val txt = app.get(url, timeout = 30L).text
            parseJson<T>(txt)
        } catch (t: Throwable) {
            logError(t)
            null
        }
    }

    private suspend fun listTabs(): List<TabInfo> {
        val data = fetchJson<TabsResult>("$mainUrl/tabs?sheet=${sheetUrl.enc()}")
            ?: return listOf(TabInfo("0", "Tất cả"))
        return data.tabs.ifEmpty { listOf(TabInfo("0", "Tất cả")) }
    }

    private suspend fun catalog(
        tab: String?,
        q: String? = null,
        limit: Int = 60,
        offset: Int = 0,
    ): Catalog {
        val sb = StringBuilder("$mainUrl/catalog?sheet=${sheetUrl.enc()}&limit=$limit&offset=$offset")
        if (!tab.isNullOrBlank()) sb.append("&tab=").append(tab.enc())
        if (!q.isNullOrBlank()) sb.append("&q=").append(q.enc())
        return fetchJson(sb.toString()) ?: Catalog(0, 0, 0, limit, emptyList(), emptyList())
    }

    private fun guessQuality(filename: String): Int {
        val f = filename.lowercase()
        return when {
            "2160p" in f || "4k" in f || "uhd" in f -> Qualities.P2160.value
            "1080p" in f || "fhd" in f -> Qualities.P1080.value
            "720p" in f || "hd" in f -> Qualities.P720.value
            "480p" in f -> Qualities.P480.value
            "360p" in f -> Qualities.P360.value
            else -> Qualities.Unknown.value
        }
    }

    private fun String.enc(): String = URLEncoder.encode(this, Charsets.UTF_8.name())

    // -------- Wire response -> SearchResponse --------

    private fun MovieItem.toSearchResponse(apiName: String): SearchResponse {
        return newMovieSearchResponse(
            this.title,
            "$apiName/${this.id}",
            if (this.type == "series") TvType.TvSeries else TvType.Movie,
            fix = false,
        ) {
            this.posterUrl = this@toSearchResponse.poster
            this.year = this@toSearchResponse.year
        }
    }

    // -------- Data models (map 1-to-1 with backend JSON) --------

    data class TabsResult(
        @JsonProperty("sheet_id") val sheetId: String? = null,
        @JsonProperty("tabs") val tabs: List<TabInfo> = emptyList(),
    )

    data class TabInfo(
        @JsonProperty("gid") val gid: String,
        @JsonProperty("title") val title: String,
    )

    data class Catalog(
        @JsonProperty("total") val total: Int,
        @JsonProperty("count") val count: Int,
        @JsonProperty("offset") val offset: Int,
        @JsonProperty("limit") val limit: Int,
        @JsonProperty("tabs") val tabs: List<TabInfo>,
        @JsonProperty("items") val items: List<MovieItem>,
    )

    data class MovieItem(
        @JsonProperty("id") val id: String,
        @JsonProperty("title") val title: String,
        @JsonProperty("original_title") val originalTitle: String? = null,
        @JsonProperty("link") val link: String = "",
        @JsonProperty("poster") val poster: String? = null,
        @JsonProperty("description") val description: String? = null,
        @JsonProperty("year") val year: Int? = null,
        @JsonProperty("type") val type: String = "movie",
        @JsonProperty("tab") val tab: String = "",
    )

    data class MovieDetail(
        @JsonProperty("id") val id: String,
        @JsonProperty("title") val title: String,
        @JsonProperty("original_title") val originalTitle: String? = null,
        @JsonProperty("link") val link: String = "",
        @JsonProperty("poster") val poster: String? = null,
        @JsonProperty("description") val description: String? = null,
        @JsonProperty("year") val year: Int? = null,
        @JsonProperty("type") val type: String = "movie",
        @JsonProperty("genre") val genre: List<String>? = null,
        @JsonProperty("files") val files: List<FileEntry> = emptyList(),
    )

    data class FileEntry(
        @JsonProperty("code") val code: String,
        @JsonProperty("name") val name: String? = null,
    )

    data class ResolveResult(
        @JsonProperty("code") val code: String,
        @JsonProperty("url") val url: String? = null,
        @JsonProperty("filename") val filename: String? = null,
        @JsonProperty("error") val error: String? = null,
    )

    companion object {
        const val PREFS_NAME = "sheetstream"
        const val PREF_BACKEND_URL = "sheetstream_backend_url"
        const val PREF_SHEET_URL = "sheetstream_sheet_url"
        const val DEFAULT_BACKEND = "http://10.0.2.2:8000"

        /** Type this in CloudStream’s main search to open the SheetStream settings dialog. */
        const val SETTINGS_SEARCH_TOKEN = "!sheetstream"
    }
}
