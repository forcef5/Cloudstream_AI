package com.sheetstream

import android.content.Context
import com.lagradost.cloudstream3.plugins.CloudstreamPlugin
import com.lagradost.cloudstream3.plugins.Plugin

@CloudstreamPlugin
class SheetStreamPlugin : Plugin() {

    override fun load(context: Context) {
        val prefs = context.getSharedPreferences("sheetstream", Context.MODE_PRIVATE)
        registerMainAPI(SheetStreamProvider(prefs))
        // Cloudstream will show this button next to the plugin in the
        // Extensions screen. The lambda receives the Activity context.
        openSettings = { ctx ->
            SheetStreamSettings.show(ctx, prefs)
        }
    }
}
