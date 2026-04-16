package com.sheetstream

import android.app.AlertDialog
import android.content.Context
import android.content.SharedPreferences
import android.text.InputType
import android.view.ViewGroup
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.TextView

/**
 * Tiny programmatic settings dialog. We avoid a dedicated layout resource so
 * the plugin stays a single .cs3 file without XML overhead.
 */
object SheetStreamSettings {

    fun show(context: Context, prefs: SharedPreferences) {
        val root = LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(context, 24), dp(context, 16), dp(context, 24), dp(context, 16))
        }

        val backendLabel = TextView(context).apply {
            text = "Backend URL (Python API)"
            textSize = 14f
        }
        val backendInput = EditText(context).apply {
            inputType = InputType.TYPE_TEXT_VARIATION_URI
            setSingleLine(true)
            hint = "https://sheetstream.onrender.com"
            setText(prefs.getString(SheetStreamProvider.PREF_BACKEND_URL, SheetStreamProvider.DEFAULT_BACKEND))
        }

        val sheetLabel = TextView(context).apply {
            text = "Google Sheet URL (hoặc ID)"
            textSize = 14f
            setPadding(0, dp(context, 16), 0, 0)
        }
        val sheetInput = EditText(context).apply {
            inputType = InputType.TYPE_TEXT_VARIATION_URI
            setSingleLine(true)
            hint = "https://docs.google.com/spreadsheets/d/<ID>/edit"
            setText(prefs.getString(SheetStreamProvider.PREF_SHEET_URL, ""))
        }

        val hint = TextView(context).apply {
            text = "Sheet phải được chia sẻ công khai (Anyone with the link).\n" +
                "Mỗi tab sẽ hiển thị thành một danh mục riêng trên trang chủ."
            textSize = 12f
            setPadding(0, dp(context, 12), 0, 0)
            alpha = 0.7f
        }

        listOf(backendLabel, backendInput, sheetLabel, sheetInput, hint).forEach {
            root.addView(
                it,
                LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT,
                    ViewGroup.LayoutParams.WRAP_CONTENT,
                ),
            )
        }

        AlertDialog.Builder(context)
            .setTitle("SheetStream")
            .setView(root)
            .setPositiveButton("Lưu") { _, _ ->
                prefs.edit()
                    .putString(
                        SheetStreamProvider.PREF_BACKEND_URL,
                        backendInput.text.toString().trim().trimEnd('/'),
                    )
                    .putString(
                        SheetStreamProvider.PREF_SHEET_URL,
                        sheetInput.text.toString().trim(),
                    )
                    .apply()
            }
            .setNegativeButton("Hủy", null)
            .show()
    }

    private fun dp(ctx: Context, v: Int): Int =
        (v * ctx.resources.displayMetrics.density).toInt()
}
