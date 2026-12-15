package com.tornadostream.app

import android.Manifest
import android.app.Activity
import android.content.Intent
import android.os.Build
import android.net.Uri
import android.os.Bundle
import android.text.InputType
import android.view.View
import android.widget.ArrayAdapter
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.ScrollView
import android.widget.Spinner
import android.widget.TextView
import com.yausername.youtubedl_android.YoutubeDL
import org.json.JSONObject
import java.net.URL
import kotlin.concurrent.thread

class MainActivity : Activity() {
    private val qualities = listOf(
        "Best quality" to "best", "Up to 1080p" to "1080", "Up to 720p" to "720",
        "Up to 480p" to "480",
        "Smaller file, 1080p (about 1.2 GB per hour)" to "compact",
        "Small file, 720p (about 600 MB per hour)" to "small",
        "Smallest file, 480p (about 300 MB per hour)" to "smallest", "Audio only" to "audio"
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
        fun bar() = ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal)
        fun label(value: String) = TextView(this).apply { text = value }
        val downloadBar = bar()
        val convertBar = bar()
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
                    startActivity(Intent(this@MainActivity, ProgressActivity::class.java))
                    link.text.clear()
                }
            }
        }
        fun column(vararg views: View) = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            views.forEach { addView(it) }
        }
        val browse = Button(this).apply {
            text = "Browse to a video (hover button)"
            setOnClickListener {
                val intent = Intent(this@MainActivity, BrowserActivity::class.java)
                firstLink(link.text.toString())?.let { intent.putExtra("url", it) }
                startActivity(intent)
            }
        }
        val details = TextView(this)
        val downloadPage = column(browse, link, quality, button,
            label("1. Download"), downloadBar, label("2. Convert"), convertBar, status, details)
        val updatePage = updatePage().apply { visibility = View.GONE }
        fun tab(name: String, page: View) = Button(this).apply {
            text = name
            setOnClickListener {
                downloadPage.visibility = View.GONE
                updatePage.visibility = View.GONE
                page.visibility = View.VISIBLE
            }
        }
        val tabs = LinearLayout(this).apply {
            addView(tab("Download", downloadPage), LinearLayout.LayoutParams(0, -2, 1f))
            addView(tab("Update", updatePage), LinearLayout.LayoutParams(0, -2, 1f))
        }
        val root = column(tabs, downloadPage, updatePage).apply { setPadding(pad, pad, pad, pad) }
        setContentView(ScrollView(this).apply { fitsSystemWindows = true; addView(root) })

        show = {
            status.text = Status.message
            details.text = Status.details
            downloadBar.progress = Status.download
            convertBar.progress = Status.convert
        }

        if (Build.VERSION.SDK_INT >= 33) {
            requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), 1)
        }
        if (savedInstanceState == null) useShared(intent)
    }

    private var show: () -> Unit = {}
    private var listener: (() -> Unit)? = null

    // Set here, not in onCreate: the browser screen uses the same listener while it is open.
    override fun onResume() {
        super.onResume()
        listener = { runOnUiThread(show) }
        Status.listener = listener
        show()
    }

    private fun updatePage(): LinearLayout {
        val version = packageManager.getPackageInfo(packageName, 0).versionName
        val info = TextView(this).apply { text = "App version $version" }
        fun action(name: String, work: () -> String) = Button(this).apply {
            text = name
            setOnClickListener {
                isEnabled = false
                info.text = "Please wait..."
                thread {
                    val result = runCatching(work).getOrElse { "Failed: ${it.message}" }
                    runOnUiThread { info.text = result; isEnabled = true }
                }
            }
        }
        // Keeps up with changes to video sites without reinstalling the app.
        val engine = action("Update downloader engine") {
            Engine(applicationContext).init()
            YoutubeDL.getInstance().updateYoutubeDL(applicationContext, YoutubeDL.UpdateChannel._STABLE)
            "Downloader engine is up to date."
        }
        val app = action("Check for a new app version") {
            val release = JSONObject(URL(
                "https://api.github.com/repos/Agally2023/Tonardo-Stream/releases/latest").readText())
            val latest = release.getString("tag_name").removePrefix("v")
            if (!newer(latest, version ?: "0")) "You have the latest version."
            else {
                runOnUiThread {
                    startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(
                        "https://github.com/Agally2023/Tonardo-Stream/releases/latest")))
                }
                "Version $latest is available. Download TornadoStream.apk from the page."
            }
        }
        return LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            listOf(info, engine, app).forEach { addView(it) }
        }
    }

    private fun newer(a: String, b: String): Boolean {
        val x = a.split(".").map { it.toIntOrNull() ?: 0 }
        val y = b.split(".").map { it.toIntOrNull() ?: 0 }
        for (i in 0 until maxOf(x.size, y.size)) {
            val difference = x.getOrElse(i) { 0 } - y.getOrElse(i) { 0 }
            if (difference != 0) return difference > 0
        }
        return false
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        useShared(intent)
    }

    override fun onDestroy() {
        if (Status.listener === listener) Status.listener = null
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
