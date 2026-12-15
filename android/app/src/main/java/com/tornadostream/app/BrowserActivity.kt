package com.tornadostream.app

import android.annotation.SuppressLint
import android.app.Activity
import android.app.AlertDialog
import android.content.Intent
import android.graphics.Bitmap
import android.net.Uri
import android.os.Bundle
import android.text.InputType
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.ViewConfiguration
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.inputmethod.EditorInfo
import android.webkit.CookieManager
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import androidx.webkit.WebViewCompat
import androidx.webkit.WebViewFeature
import org.json.JSONObject
import kotlin.math.abs

/** A browser with the green honeycomb hovering over any video it finds. Tap it to download. */
class BrowserActivity : Activity() {
    /** Video addresses seen on the current page: address to "is the main playlist". */
    val found = LinkedHashMap<String, Boolean>()
    lateinit var button: ImageView
        private set
    private lateinit var web: WebView
    private lateinit var screen: FrameLayout // the page, any full screen video, and the button
    private var listener: (() -> Unit)? = null
    private var hasVideo = false
    private var dragged = false
    private var fullScreen: View? = null
    private var leaveFullScreen: WebChromeClient.CustomViewCallback? = null

    private fun dp(value: Int) = (value * resources.displayMetrics.density).toInt()

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val address = EditText(this).apply {
            hint = "Website or search"
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI
            imeOptions = EditorInfo.IME_ACTION_GO
            setSingleLine()
            setSelectAllOnFocus(true)
        }
        web = WebView(this)
        val status = TextView(this).apply { setPadding(dp(8), dp(4), dp(8), dp(4)) }
        fun go() {
            web.loadUrl(address(address.text.toString()))
            web.requestFocus()
        }
        address.setOnEditorActionListener { _, _, _ -> go(); true }
        val bar = LinearLayout(this).apply {
            addView(address, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
            addView(Button(this@BrowserActivity).apply { text = "Go"; setOnClickListener { go() } })
        }

        button = ImageView(this).apply {
            setImageResource(R.drawable.icon)
            contentDescription = "Download this video"
            elevation = dp(12).toFloat()
            visibility = View.GONE
            setOnClickListener { offer() }
        }
        screen = FrameLayout(this).apply {
            addView(web, MATCH_PARENT, MATCH_PARENT)
            addView(button, FrameLayout.LayoutParams(dp(56), dp(56), Gravity.TOP or Gravity.LEFT))
        }
        makeDraggable()
        setContentView(LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            fitsSystemWindows = true
            addView(bar)
            addView(screen, LinearLayout.LayoutParams(MATCH_PARENT, 0, 1f))
            addView(status)
        })

        web.settings.javaScriptEnabled = true
        web.settings.domStorageEnabled = true
        // Without the "wv" mark, sites treat this like the phone's ordinary browser.
        web.settings.userAgentString =
            web.settings.userAgentString.replace("; wv", "").replace("Version/4.0 ", "")
        CookieManager.getInstance().setAcceptThirdPartyCookies(web, true) // video players in frames
        watch()
        web.webViewClient = object : WebViewClient() {
            override fun onPageStarted(view: WebView, url: String, icon: Bitmap?) {
                found.clear()
                hasVideo = false
                dragged = false
                refresh()
                address.setText(url)
            }

            override fun doUpdateVisitedHistory(view: WebView, url: String, isReload: Boolean) {
                if (!address.hasFocus()) address.setText(url)
            }

            // Pages only: links that try to open other apps are mostly advertising.
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest) =
                request.url.scheme !in listOf("http", "https")

            override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest):
                    WebResourceResponse? {
                val url = request.url.toString()
                if (VIDEO_FILE.containsMatchIn(request.url.path ?: "")) view.post { add(url, false) }
                return null
            }
        }
        web.webChromeClient = object : WebChromeClient() {
            override fun onShowCustomView(view: View, callback: CustomViewCallback) {
                fullScreen = view
                leaveFullScreen = callback
                screen.addView(view, screen.indexOfChild(button), FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
                web.visibility = View.INVISIBLE
                button.x = (screen.width - dp(64)).toFloat()
                button.y = dp(8).toFloat()
            }

            override fun onHideCustomView() {
                fullScreen?.let { screen.removeView(it) }
                fullScreen = null
                web.visibility = View.VISIBLE
                leaveFullScreen?.onCustomViewHidden()
            }
        }

        listener = {
            runOnUiThread {
                status.text = listOf(Status.message, Status.details).filter { it.isNotEmpty() }
                    .joinToString("\n")
                status.visibility = if (status.text.isEmpty()) View.GONE else View.VISIBLE
            }
        }
        Status.listener = listener
        listener?.invoke()
        web.loadUrl(intent.getStringExtra("url") ?: "https://www.google.com")
    }

    private fun address(text: String): String {
        val typed = text.trim()
        return when {
            typed.startsWith("http://") || typed.startsWith("https://") -> typed
            "." in typed && " " !in typed -> "https://$typed"
            else -> "https://www.google.com/search?q=" + Uri.encode(typed)
        }
    }

    /** Runs a small script in the page and in every frame inside it, where players usually live. */
    private fun watch() {
        if (!WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER) ||
            !WebViewFeature.isFeatureSupported(WebViewFeature.DOCUMENT_START_SCRIPT)) return
        WebViewCompat.addWebMessageListener(web, "tornadoStream", setOf("*")) { _, message, _, mainFrame, _ ->
            val data = runCatching { JSONObject(message.data ?: "") }.getOrNull() ?: return@addWebMessageListener
            data.optString("stream").takeIf { it.startsWith("http") }
                ?.let { add(it, data.optBoolean("master")) }
            if (data.optBoolean("video")) {
                hasVideo = true
                refresh()
            }
            val box = data.optJSONArray("box")
            if (mainFrame && box != null && !dragged && fullScreen == null) {
                // Sit on the top right corner of the video, following it as the page scrolls.
                val scale = web.width / box.getDouble(2)
                button.x = (box.getDouble(0) * scale - dp(64)).toFloat()
                    .coerceIn(0f, maxOf(0, web.width - dp(56)).toFloat())
                button.y = (box.getDouble(1) * scale + dp(8)).toFloat()
                    .coerceIn(0f, maxOf(0, web.height - dp(56)).toFloat())
            }
        }
        WebViewCompat.addDocumentStartJavaScript(web, SCRIPT, setOf("*"))
    }

    private fun add(url: String, master: Boolean) {
        found[url] = master || found[url] == true
        while (found.size > 12) found.remove(found.keys.first())
        refresh()
    }

    private fun refresh() {
        button.visibility = if (hasVideo || found.isNotEmpty()) View.VISIBLE else View.GONE
    }

    @SuppressLint("ClickableViewAccessibility")
    private fun makeDraggable() {
        val slop = ViewConfiguration.get(this).scaledTouchSlop
        var downX = 0f
        var downY = 0f
        var startX = 0f
        var startY = 0f
        var moving = false
        button.setOnTouchListener { view, event ->
            when (event.action) {
                MotionEvent.ACTION_DOWN -> {
                    downX = event.rawX
                    downY = event.rawY
                    startX = view.x
                    startY = view.y
                    moving = false
                }
                MotionEvent.ACTION_MOVE -> {
                    if (abs(event.rawX - downX) > slop || abs(event.rawY - downY) > slop) moving = true
                    if (moving) {
                        dragged = true
                        view.x = startX + event.rawX - downX
                        view.y = startY + event.rawY - downY
                    }
                }
                MotionEvent.ACTION_UP -> if (!moving) view.performClick()
            }
            true
        }
    }

    /** What can be downloaded here, the most likely first. */
    private fun offer() {
        val page = web.url ?: return
        val host = Uri.parse(page).host ?: ""
        val known = KNOWN.any { host == it || host.endsWith(".$it") }
        // Main playlists first, then the latest seen: earlier ones tend to be advertising.
        val streams = found.keys.reversed().sortedByDescending { found[it] == true }
        val choices = mutableListOf<Pair<String, String>>()
        streams.forEach { url ->
            val kind = if (VIDEO_FILE.find(Uri.parse(url).path ?: "")?.value?.contains("m3u8") == false)
                "File" else "Stream"
            choices.add("$kind: ${Uri.parse(url).lastPathSegment ?: "video"} (${Uri.parse(url).host})" to url)
        }
        val whole = "The video on this page" to page
        if (known || choices.isEmpty()) choices.add(0, whole) else choices.add(whole)
        AlertDialog.Builder(this).setTitle("Download")
            .setItems(choices.map { it.first }.toTypedArray()) { _, i -> quality(choices[i].second, page) }
            .show()
    }

    private fun quality(url: String, page: String) {
        val names = arrayOf("Best quality", "Up to 1080p", "Up to 720p", "Up to 480p",
            "Smaller file, 1080p (1.2 GB per hour)", "Small file, 720p (600 MB per hour)",
            "Smallest file, 480p (300 MB per hour)", "Audio only")
        val values = arrayOf("best", "1080", "720", "480", "compact", "small", "smallest", "audio")
        AlertDialog.Builder(this).setTitle("Quality").setItems(names) { _, i ->
            val stream = url != page
            // The page's own heading is a better name than the tab title, which is full of advertising.
            web.evaluateJavascript(HEADING) { result ->
                val heading = (runCatching { org.json.JSONTokener(result).nextValue() }.getOrNull() as? String)
                    ?.takeIf { it.isNotBlank() } ?: web.title
                startForegroundService(Intent(this, DownloadService::class.java)
                    .putExtra("url", url)
                    .putExtra("quality", values[i])
                    .putExtra("agent", web.settings.userAgentString)
                    .putExtra("referer", if (stream) page else null)
                    .putExtra("title", if (stream) heading else null)
                    .putExtra("cookies", cookies(listOf(url, page))))
                startActivity(Intent(this, ProgressActivity::class.java))
            }
        }.show()
    }

    /** The page's sign-in cookies, in the file format the downloader reads. */
    private fun cookies(urls: List<String>): String? {
        val lines = LinkedHashSet<String>()
        for (url in urls) {
            val host = Uri.parse(url).host ?: continue
            CookieManager.getInstance().getCookie(url)?.split("; ")?.forEach {
                val name = it.substringBefore('=')
                lines.add("$host\tFALSE\t/\tFALSE\t2147483647\t$name\t${it.substringAfter('=', "")}")
            }
        }
        return if (lines.isEmpty()) null else "# Netscape HTTP Cookie File\n" + lines.joinToString("\n") + "\n"
    }

    override fun onResume() {
        super.onResume()
        Status.listener = listener // the download window takes it while open
        listener?.invoke()
    }

    @Deprecated("Deprecated in Java")
    override fun onBackPressed() {
        when {
            fullScreen != null -> web.webChromeClient?.onHideCustomView()
            web.canGoBack() -> web.goBack()
            else -> @Suppress("DEPRECATION") super.onBackPressed()
        }
    }

    override fun onDestroy() {
        // The main screen resumes before this one is destroyed, so only remove our own.
        if (Status.listener === listener) Status.listener = null
        web.destroy()
        super.onDestroy()
    }

    private companion object {
        val VIDEO_FILE = Regex("""\.(m3u8|mpd|mp4|webm|m4v|mkv|mp3|m4a|aac|ogg|opus|wav|flac)$""", RegexOption.IGNORE_CASE)
        // Sites the downloader reads best from the page's own link.
        val KNOWN = listOf("youtube.com", "youtu.be", "facebook.com", "instagram.com", "tiktok.com",
            "twitter.com", "x.com", "vimeo.com", "dailymotion.com", "reddit.com", "twitch.tv")

        const val HEADING = """
(() => {
  const meta = document.querySelector('meta[property="og:title"], meta[name="twitter:title"]');
  const heading = document.querySelector('h1');
  return [meta && meta.content, heading && heading.textContent, document.title]
    .map(t => (t || '').trim()).find(t => t.length > 2 && t.length < 200) || '';
})()
"""

        // Movie sites often disguise a playlist as a .txt or .jpg file, so look at what comes back.
        const val SCRIPT = """
(() => {
  if (window.__tornado) return;
  window.__tornado = true;
  const say = message => { try { tornadoStream.postMessage(JSON.stringify(message)); } catch (e) {} };
  const check = (url, start) => {
    if (start.startsWith('#EXTM3U')) {
      say({ stream: new URL(url, location.href).href, master: start.includes('#EXT-X-STREAM-INF') });
    }
  };
  const text = bytes => new TextDecoder().decode(bytes.slice(0, 2000));
  const realFetch = window.fetch;
  window.fetch = async function (...args) {
    const response = await realFetch.apply(this, args);
    try {
      const reader = response.clone().body.getReader();
      reader.read().then(({ value }) => { if (value) check(response.url, text(value)); reader.cancel(); })
        .catch(() => {});
    } catch (e) {}
    return response;
  };
  const realSend = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.send = function (...args) {
    this.addEventListener('load', () => {
      try {
        if (this.responseType === '' || this.responseType === 'text') check(this.responseURL, this.responseText.slice(0, 2000));
        else if (this.responseType === 'arraybuffer') check(this.responseURL, text(this.response));
      } catch (e) {}
    });
    return realSend.apply(this, args);
  };
  const largest = selector => [...document.querySelectorAll(selector)]
    .map(element => ({ element, box: element.getBoundingClientRect() }))
    .filter(x => x.box.width > 150 && x.box.height > 80)
    .sort((a, b) => b.box.width * b.box.height - a.box.width * a.box.height)[0];
  setInterval(() => {
    const video = largest('video');
    const playing = [...document.querySelectorAll('audio')].find(a => !a.paused && a.currentSrc);
    if (video) say({ video: true, stream: video.element.currentSrc || '' });
    else if (playing) say({ video: true, stream: playing.currentSrc });
    if (window === top) {
      const target = video || largest('iframe');
      if (target) say({ box: [target.box.right, target.box.top, innerWidth] });
    }
  }, 500);
})();
"""
    }
}
