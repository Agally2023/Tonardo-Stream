package com.tornadostream.app

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.ContentValues
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Environment
import android.os.Handler
import android.os.IBinder
import android.net.wifi.WifiManager
import android.os.Looper
import android.os.PowerManager
import android.text.format.DateFormat
import android.provider.MediaStore
import android.webkit.MimeTypeMap
import com.yausername.youtubedl_android.YoutubeDL
import java.io.File
import java.util.Date
import java.util.UUID
import java.util.concurrent.Executors

/** What the screen shows about the current download. */
object Status {
    @Volatile var message = ""
    @Volatile var download = 0
    @Volatile var convert = 0
    @Volatile var details = "" // size, speed and time left
    @Volatile var stop = false
    @Volatile var process: String? = null
    @Volatile var busy = false

    fun cancel() {
        stop = true
        process?.let { runCatching { YoutubeDL.getInstance().destroyProcessById(it) } }
    }
    @Volatile var listener: (() -> Unit)? = null

    fun set(message: String, download: Int = this.download, convert: Int = this.convert) {
        this.message = message
        this.download = download
        this.convert = convert
        listener?.invoke()
    }
}

/** Downloads one link at a time and keeps running when the app is in the background. */
class DownloadService : Service() {
    private val worker = Executors.newSingleThreadExecutor()
    private val main = Handler(Looper.getMainLooper())
    private var waiting = 0 // only touched on the main thread
    private var updated = false

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        getSystemService(NotificationManager::class.java).createNotificationChannel(
            NotificationChannel("downloads", "Downloads", NotificationManager.IMPORTANCE_LOW))
        startForeground(1, notification("Downloading..."), ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC)
        val url = intent?.getStringExtra("url")
        val quality = intent?.getStringExtra("quality") ?: "best"
        if (url != null) {
            // Anything left from a download the system cut short is only taking up space.
            if (waiting == 0) File(filesDir, "work").deleteRecursively()
            val source = Source(url, intent.getStringExtra("referer"), intent.getStringExtra("agent"),
                intent.getStringExtra("cookies"), intent.getStringExtra("title"))
            waiting++
            worker.execute {
                // Keeps a long download going with the screen off.
                val awake = getSystemService(PowerManager::class.java)
                    .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "tornado:download")
                @Suppress("DEPRECATION")
                val wifi = getSystemService(WifiManager::class.java)
                    .createWifiLock(WifiManager.WIFI_MODE_FULL_HIGH_PERF, "tornado:download")
                awake.acquire()
                wifi.acquire()
                try {
                    download(source, quality)
                } finally {
                    wifi.release()
                    awake.release()
                }
                main.post {
                    if (--waiting == 0) {
                        stopForeground(STOP_FOREGROUND_DETACH)
                        getSystemService(NotificationManager::class.java)
                            .notify(1, notification(Status.message))
                        stopSelf()
                    }
                }
            }
        }
        return START_NOT_STICKY
    }

    // Tapping the notification opens the download window.
    private fun notification(text: String) = Notification.Builder(this, "downloads")
        .setSmallIcon(R.drawable.icon)
        .setContentTitle("Tornado Stream")
        .setContentText(text)
        .setOnlyAlertOnce(true)
        .setProgress(100, Status.download, Status.download == 0 && Status.busy)
        .setContentIntent(PendingIntent.getActivity(this, 0, Intent(this, ProgressActivity::class.java),
            PendingIntent.FLAG_IMMUTABLE))
        .build()

    private fun describe(stats: Stats): String {
        if (stats.total == 0L) {
            return "Size not stated by the site • ${Sizing.readable(stats.got)} received"
        }
        val size = (if (stats.exact) "" else "about ") + Sizing.readable(stats.total)
        if (stats.got == 0L) return "File size $size"
        var text = "${Sizing.readable(stats.got)} of $size • ${Sizing.readable(stats.rate)}/s"
        stats.left?.let { text += "\n" + timeLeft(it) }
        return text
    }

    private fun timeLeft(left: Long): String {
        val time = when {
            left >= 3600 -> "${left / 3600} h ${left % 3600 / 60} min"
            left >= 60 -> "${left / 60} min ${left % 60} s"
            else -> "$left s"
        }
        val done = DateFormat.getTimeFormat(this).format(Date(System.currentTimeMillis() + left * 1000))
        return "$time left (finishes about $done)"
    }

    private fun download(source: Source, quality: String) {
        val folder = File(filesDir, "work/" + UUID.randomUUID())
        try {
            Status.details = ""
            Status.stop = false
            Status.busy = true
            Status.set("Preparing...", 0, 0)
            val engine = Engine(applicationContext)
            engine.init()
            if (!updated) {
                // Video sites change often. If the update fails, the built-in copy is used.
                runCatching {
                    YoutubeDL.getInstance().updateYoutubeDL(applicationContext, YoutubeDL.UpdateChannel._STABLE)
                }.onSuccess { updated = true }
            }
            Status.set("Reading the video and its size...")
            var shown = 0L
            var converting = 0L // when conversion began
            val result = engine.download(source, quality, folder,
                { Status.set("Downloading $it%", it) },
                { percent ->
                    // Making a long video smaller takes a while, so say how long.
                    val now = System.currentTimeMillis()
                    if (converting == 0L) converting = now
                    val spent = (now - converting) / 1000
                    Status.details = if (percent in 2..99 && spent > 3)
                        timeLeft(spent * (100 - percent) / percent) else ""
                    Status.set("Converting $percent%", convert = percent)
                },
                { stats ->
                    Status.details = describe(stats)
                    Status.set(Status.message)
                    if (System.currentTimeMillis() - shown > 3000) {
                        shown = System.currentTimeMillis()
                        getSystemService(NotificationManager::class.java).notify(1,
                            notification("${Status.message} • ${Status.details.substringBefore('\n')}"))
                    }
                })
            Status.details = ""
            Status.set("Saving...")
            result.files.forEach { publish(it); it.delete() }
            Status.set("Saved in Download/TornadoStream" + result.note)
        } catch (e: Exception) {
            val error = e.message ?: e.javaClass.simpleName
            Status.details = ""
            if (Status.stop) Status.set("Stopped") else Status.set("Failed: " + if ("Unsupported URL" in error)
                "This page cannot be read from its link. Try the link of the video itself."
                else error.trim().takeLast(300))
        } finally {
            Status.busy = false
            folder.deleteRecursively()
        }
    }

    /** Copies a finished file into the phone's Download folder. */
    private fun publish(file: File) {
        val values = ContentValues().apply {
            put(MediaStore.Downloads.DISPLAY_NAME, file.name)
            put(MediaStore.Downloads.MIME_TYPE,
                MimeTypeMap.getSingleton().getMimeTypeFromExtension(file.extension.lowercase())
                    ?: "application/octet-stream")
            put(MediaStore.Downloads.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS + "/TornadoStream")
            put(MediaStore.Downloads.IS_PENDING, 1)
        }
        val uri = contentResolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values)
            ?: error("Could not create the file in Downloads.")
        try {
            contentResolver.openOutputStream(uri)!!.use { out -> file.inputStream().use { it.copyTo(out) } }
        } catch (e: Exception) {
            contentResolver.delete(uri, null, null)
            throw e
        }
        contentResolver.update(uri, ContentValues().apply { put(MediaStore.Downloads.IS_PENDING, 0) }, null, null)
    }
}
