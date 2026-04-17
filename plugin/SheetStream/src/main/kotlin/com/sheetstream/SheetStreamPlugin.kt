package com.sheetstream

import com.lagradost.cloudstream3.plugins.BasePlugin
import com.lagradost.cloudstream3.plugins.CloudstreamPlugin

/**
 * Entry point for the .cs3 plugin. Must extend [BasePlugin] (from the CloudStream
 * **library** artifact). The app-only [com.lagradost.cloudstream3.plugins.Plugin] class
 * is not on the extension compile classpath, so it cannot be subclassed here.
 *
 * Runtime configuration uses [android.content.SharedPreferences] via
 * [com.lagradost.api.getContext]. Open the settings dialog by searching **`!sheetstream`**
 * in the app’s main search (see [SheetStreamProvider.search]).
 */
@CloudstreamPlugin
class SheetStreamPlugin : BasePlugin() {

    override fun load() {
        registerMainAPI(SheetStreamProvider())
    }
}
