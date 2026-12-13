package com.tornadostream.app

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.ContentValues
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Environment
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.provider.MediaStore
import android.webkit.MimeTypeMap
import com.yausername.aria2c.Aria2c
import com.yausername.ffmpeg.FFmpeg
import com.yausername.youtubedl_android.YoutubeDL
import com.yausername.youtubedl_android.YoutubeDLRequest
import java.io.File
import java.util.UUID
import java.util.concurrent.Executors

/** What the screen shows about the current download. */
object Status {
    @Volatile var message = ""
    @Volatile var percent = 0
    @Volatile var listener: (() -> Unit)? = null

    fun set(message: String, percent: Int = this.percent) {
        this.message = message
        this.percent = percent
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
            waiting++
            worker.execute {
                download(url, quality)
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

    private fun notification(text: String) = Notification.Builder(this, "downloads")
        .setSmallIcon(R.drawable.icon)
        .setContentTitle("Tornado Stream")
        .setContentText(text)
        .setOnlyAlertOnce(true)
        .build()

    private fun download(url: String, quality: String) {
        val folder = File(cacheDir, "download-" + UUID.randomUUID())
        try {
            Status.set("Preparing...", 0)
            YoutubeDL.getInstance().init(applicationContext)
            FFmpeg.init(applicationContext)
            Aria2c.init(applicationContext)
            if (!updated) {
                // Video sites change often. If the update fails, the built-in copy is used.
                runCatching {
                    YoutubeDL.getInstance().updateYoutubeDL(applicationContext, YoutubeDL.UpdateChannel._STABLE)
                }.onSuccess { updated = true }
            }
            // Some sites refuse multiple connections, so retry without turbo.
            try {
                fetch(url, quality, folder, turbo = true)
            } catch (e: Exception) {
                folder.deleteRecursively()
                Status.set("Retrying...", 0)
                fetch(url, quality, folder, turbo = false)
            }
            val files = folder.listFiles().orEmpty()
                .filter { it.isFile && it.extension !in listOf("part", "ytdl", "aria2") }
            check(files.isNotEmpty()) { "Nothing was downloaded." }
            files.forEach(::publish)
            Status.set("Saved in Download/TornadoStream", 100)
        } catch (e: Exception) {
            Status.set("Failed: " + (e.message ?: e.javaClass.simpleName).trim().takeLast(300), 0)
        } finally {
            folder.deleteRecursively()
        }
    }

    private fun fetch(url: String, quality: String, folder: File, turbo: Boolean) {
        folder.mkdirs()
        val request = YoutubeDLRequest(url)
        request.addOption("-o", "${folder.absolutePath}/%(title).80B [%(id)s] $quality.%(ext)s")
        request.addOption("--no-playlist")
        request.addOption("--concurrent-fragments", 8)
        if (turbo) {
            request.addOption("--downloader", "libaria2c.so")
            request.addOption("--downloader-args", "aria2c:-x8 -s8 -k1M")
        }
        if (quality == "audio") {
            request.addOption("-f", "bestaudio/best")
            request.addOption("-x")
            request.addOption("--audio-format", "mp3")
        } else {
            request.addOption("-f", "bv*+ba/b")
            if (quality != "best") request.addOption("-S", "res:$quality")
        }
        YoutubeDL.getInstance().execute(request, UUID.randomUUID().toString()) { percent, _, _ ->
            if (percent >= 0) Status.set("Downloading ${percent.toInt()}%", percent.toInt())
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
