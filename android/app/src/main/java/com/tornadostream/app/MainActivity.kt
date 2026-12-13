package com.tornadostream.app

import android.Manifest
import android.app.Activity
import android.content.Intent
import android.os.Build
import android.os.Bundle
import android.text.InputType
import android.widget.ArrayAdapter
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.Spinner
import android.widget.TextView

class MainActivity : Activity() {
    private val qualities = listOf(
        "Best quality" to "best", "Up to 1080p" to "1080", "Up to 720p" to "720",
        "Up to 480p" to "480", "Audio only" to "audio"
    )
    private lateinit var link: EditText

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val pad = (16 * resources.displayMetrics.density).toInt()

        link = EditText(this).apply {
            hint = "Paste a video link"
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI
            setSingleLine()
        }
        val quality = Spinner(this).apply {
            adapter = ArrayAdapter(
                this@MainActivity, android.R.layout.simple_spinner_dropdown_item,
                qualities.map { it.first })
        }
        val status = TextView(this)
        val bar = ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal)
        val button = Button(this).apply {
            text = "Download"
            setOnClickListener {
                val url = firstLink(link.text.toString())
                if (url == null) {
                    status.text = "Enter a valid http or https link."
                } else {
                    startForegroundService(
                        Intent(this@MainActivity, DownloadService::class.java)
                            .putExtra("url", url)
                            .putExtra("quality", qualities[quality.selectedItemPosition].second))
                    link.text.clear()
                }
            }
        }
        setContentView(LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(pad, pad, pad, pad)
            fitsSystemWindows = true
            listOf(link, quality, button, bar, status).forEach { addView(it) }
        })

        Status.listener = {
            runOnUiThread {
                status.text = Status.message
                bar.progress = Status.percent
            }
        }
        Status.listener?.invoke()

        if (Build.VERSION.SDK_INT >= 33) {
            requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), 1)
        }
        if (savedInstanceState == null) useShared(intent)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        useShared(intent)
    }

    override fun onDestroy() {
        Status.listener = null
        super.onDestroy()
    }

    // A shared link is filled in; the user picks the quality and taps Download.
    private fun useShared(intent: Intent) {
        if (intent.action != Intent.ACTION_SEND) return
        firstLink(intent.getStringExtra(Intent.EXTRA_TEXT) ?: "")?.let { link.setText(it) }
    }

    // Apps often share a title along with the link.
    private fun firstLink(text: String) = Regex("""https?://\S+""").find(text)?.value
}
