package com.tornadostream.app

import android.content.Context
import android.os.SystemClock
import android.system.Os
import com.yausername.aria2c.Aria2c
import com.yausername.ffmpeg.FFmpeg
import com.yausername.youtubedl_android.YoutubeDL
import com.yausername.youtubedl_android.YoutubeDLRequest
import org.json.JSONObject
import java.io.File
import java.util.UUID
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.concurrent.thread

/** A link, and what the in-app browser knows about it that the site may ask for. */
class Source(val url: String, val referer: String? = null, val agent: String? = null,
             val cookies: String? = null, val title: String? = null)

/** Where a download stands. total is 0 when the size cannot be told. */
class Stats(val got: Long, val total: Long, val exact: Boolean, val rate: Long, val left: Long?)

class NoSpace(message: String) : Exception(message)

/** Choices that make the file smaller. The same figures as convert.py in the computer app. */
class Level(val height: Int, val video: Int, val audio: Int) { // kbit/s
    /** About how big the smaller file will be, or 0 if shrinking would gain little. */
    fun size(seconds: Double, sourceBytes: Long): Long {
        val target = ((video + audio) * 125 * seconds).toLong()
        return if (target > 0 && sourceBytes > target * 1.25) target else 0
    }

    companion object {
        val ALL = mapOf("compact" to Level(1080, 2500, 128), "small" to Level(720, 1200, 96),
            "smallest" to Level(480, 600, 64))
    }
}

/** Stage 1 downloads the video and audio as they are. Stage 2 converts them. */
class Engine(private val context: Context) {
    fun init() {
        YoutubeDL.getInstance().init(context)
        FFmpeg.init(context)
        Aria2c.init(context)
    }

    class Result(val files: List<File>, val note: String)

    fun download(source: Source, quality: String, folder: File,
                 onDownload: (Int) -> Unit, onConvert: (Int) -> Unit,
                 onStats: (Stats) -> Unit = {}): Result {
        folder.mkdirs()
        val cookies = source.cookies?.let { File(folder, "cookies.txt").apply { writeText(it) } }
        // Some sites refuse multiple connections, so retry without turbo.
        val (parts, name) = try {
            try {
                fetch(source, cookies, quality, File(folder, "turbo"), true, onDownload, onStats)
            } catch (e: NoSpace) {
                throw e
            } catch (e: Exception) {
                File(folder, "turbo").deleteRecursively()
                fetch(source, cookies, quality, File(folder, "plain"), false, onDownload, onStats)
            }
        } finally {
            cookies?.delete()
        }
        if (Status.stop) throw Exception("Stopped")
        onDownload(100)
        val result = convert(parts, name, quality, folder, onConvert)
        onConvert(100)
        return result
    }

    private fun request(source: Source, cookies: File?, quality: String) =
        YoutubeDLRequest(source.url).apply {
            addOption("--playlist-items", "1")
            addOption("--fixup", "never") // stage 2 repairs and converts
            source.referer?.let { addOption("--add-header", "Referer:$it") }
            source.agent?.let { addOption("--user-agent", it) }
            cookies?.let { addOption("--cookies", it.absolutePath) }
            if (quality != "best" && quality != "audio") {
                addOption("-S", "res:${Level.ALL[quality]?.height ?: quality}")
            }
        }

    /** Bytes really written, even when turbo has reserved gaps in a file. */
    private fun onDisk(folder: File) = folder.walk().filter { it.isFile }.sumOf { file ->
        runCatching { Os.stat(file.path).let { minOf(it.st_size, it.st_blocks * 512) } }.getOrDefault(0L)
    }

    private fun fetch(source: Source, cookies: File?, quality: String, folder: File, turbo: Boolean,
                      onDownload: (Int) -> Unit, onStats: (Stats) -> Unit): Pair<List<File>, String> {
        folder.mkdirs()
        // Ask which formats would be chosen, then fetch each one separately.
        val ask = request(source, cookies, quality)
        ask.addOption("-f", if (quality == "audio") "bestaudio/best" else "bv*+ba/b")
        ask.addOption("-J")
        var info = JSONObject(YoutubeDL.getInstance().execute(ask).out.trim())
        info.optJSONArray("entries")?.let { info = it.getJSONObject(0) }
        val chosen = info.optJSONArray("requested_formats")
            ?.let { list -> (0 until list.length()).map { list.getJSONObject(it) } } ?: listOf(info)
        val ids = chosen.map { it.optString("format_id") }.filter { it.isNotEmpty() }
        check(ids.isNotEmpty()) { "No video was found on this page." }
        val host = runCatching { java.net.URI(source.referer ?: source.url).host }.getOrNull() ?: ""
        val name = Names.tidy(source.title, host)
            .ifEmpty { Names.tidy(info.optString("title"), host) }
            .ifEmpty { java.text.SimpleDateFormat("'Video' yyyy-MM-dd HH-mm", java.util.Locale.US).format(java.util.Date()) }

        val headers = mutableMapOf<String, String>()
        source.referer?.let { headers["Referer"] = it }
        source.agent?.let { headers["User-Agent"] = it }
        val (total, exact) = Sizing.measure(chosen, info.optDouble("duration", 0.0), headers)
        // The file is written twice while converting and saving.
        if (total > 0 && folder.usableSpace < total * 2) {
            throw NoSpace("Not enough space. This video is ${Sizing.readable(total)} and needs " +
                "${Sizing.readable(total * 2)} free while it is saved.")
        }
        onStats(Stats(0, total, exact, 0, null))

        val get = request(source, cookies, quality)
        get.addOption("-f", ids.joinToString(","))
        get.addOption("-o", "${folder.absolutePath}/part.%(format_id)s.%(ext)s")
        get.addOption("--concurrent-fragments", 8)
        if (turbo) {
            get.addOption("--downloader", "libaria2c.so")
            get.addOption("--downloader-args", "aria2c:-x8 -s8 -k1M --file-allocation=none")
        }
        var part = -1
        val running = AtomicBoolean(true)
        val watcher = thread {
            val speed = Speed()
            while (running.get()) {
                val got = onDisk(folder)
                val whole = if (total > 0) maxOf(total, got) else 0
                val (rate, left) = speed.update(got, whole, SystemClock.elapsedRealtime())
                if (total > 0) onDownload((got * 100 / whole).toInt().coerceIn(0, 99))
                onStats(Stats(got, whole, exact && got <= total, rate, left))
                runCatching { Thread.sleep(1000) }
            }
        }
        try {
            Status.process = UUID.randomUUID().toString()
            YoutubeDL.getInstance().execute(get, Status.process) { percent, _, line ->
                if (line.contains("Destination:")) part++
                if (total == 0L && percent >= 0) {
                    onDownload(((maxOf(part, 0) * 100 + percent) / ids.size).toInt().coerceIn(0, 99))
                }
            }
        } finally {
            running.set(false)
            watcher.interrupt()
            watcher.join()
        }
        val parts = folder.listFiles().orEmpty()
            .filter { it.name.startsWith("part.") && it.extension !in listOf("part", "ytdl", "aria2") }
            .sorted()
        check(parts.isNotEmpty()) { "Nothing was downloaded." }
        return parts to name
    }

    private class Info(val video: Boolean, val audio: Boolean, val seconds: Double)

    private fun ffmpeg(args: List<String>): Process {
        val libraries = File(context.noBackupFilesDir, "youtubedl-android/packages")
        val builder = ProcessBuilder(
            listOf(context.applicationInfo.nativeLibraryDir + "/libffmpeg.so") + args)
        builder.environment()["LD_LIBRARY_PATH"] =
            listOf("python", "ffmpeg", "aria2c").joinToString(":") { "$libraries/$it/usr/lib" }
        builder.environment()["TMPDIR"] = context.cacheDir.absolutePath
        return builder.redirectErrorStream(true).start()
    }

    private fun probe(file: File): Info {
        val process = ffmpeg(listOf("-hide_banner", "-i", file.absolutePath))
        val text = process.inputStream.bufferedReader().readText()
        process.waitFor()
        val time = Regex("""Duration: (\d+):(\d+):([\d.]+)""").find(text)?.groupValues
        val seconds = if (time == null) 0.0
            else time[1].toInt() * 3600 + time[2].toInt() * 60 + time[3].toDouble()
        check(text.contains("Input #") || text.contains("Invalid data")) {
            "The converter could not start: " + text.takeLast(200)
        }
        val video = text.lines().any { "Video:" in it && "attached pic" !in it }
        return Info(video, "Audio:" in text, seconds)
    }

    private fun run(args: List<String>, output: File, seconds: Double, onConvert: (Int) -> Unit): Boolean {
        val process = ffmpeg(listOf("-y", "-nostdin", "-loglevel", "error", "-nostats",
            "-progress", "pipe:1") + args + output.absolutePath)
        process.inputStream.bufferedReader().forEachLine { line ->
            val time = line.removePrefix("out_time_us=").toLongOrNull()
            if (line.startsWith("out_time_us=") && time != null && seconds > 0) {
                onConvert((time / 10_000 / seconds).toInt().coerceIn(0, 99))
            }
        }
        val ok = process.waitFor() == 0 && output.exists()
        if (!ok) output.delete()
        return ok
    }

    /** Encodes again at a lower bit rate. H.264 and AAC play on every phone and computer. */
    private fun shrink(video: File, audio: File?, level: Level): List<String> {
        // The shorter side is limited, so tall videos work too.
        val h = level.height
        val scale = "scale='if(gt(iw,ih),-2,trunc(min($h,iw)/2)*2)':" +
            "'if(gt(iw,ih),trunc(min($h,ih)/2)*2,-2)'"
        val args = mutableListOf("-i", video.absolutePath)
        if (audio != null) args += listOf("-i", audio.absolutePath)
        args += listOf("-map", "0:v:0", "-map", if (audio != null) "1:a:0" else "0:a:0?", "-vf", scale,
            "-c:v", "libx264", "-preset", "veryfast", "-b:v", "${level.video}k",
            "-maxrate", "${level.video * 3 / 2}k", "-bufsize", "${level.video * 3}k",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "${level.audio}k", "-ac", "2",
            "-movflags", "+faststart")
        return args
    }

    /** A conversion that fails never loses the download: the parts are kept instead. */
    private fun convert(parts: List<File>, name: String, quality: String, folder: File,
                        onConvert: (Int) -> Unit): Result {
        try {
            val info = parts.associateWith(::probe)
            val seconds = info.values.maxOf { it.seconds }
            val video = parts.firstOrNull { info.getValue(it).video }
            val audio = parts.firstOrNull { info.getValue(it).audio && it != video }
            if (quality == "audio") {
                val source = audio ?: parts.firstOrNull { info.getValue(it).audio }
                if (source != null) {
                    val out = File(folder, "$name.mp3")
                    val args = listOf("-i", source.absolutePath, "-vn", "-c:a", "libmp3lame", "-q:a", "2")
                    if (run(args, out, seconds, onConvert)) {
                        parts.forEach { it.delete() }
                        return Result(listOf(out), "")
                    }
                }
            } else if (video != null) {
                var why = ""
                val level = Level.ALL[quality]
                if (level != null) {
                    val size = listOfNotNull(video, audio).sumOf { it.length() }
                    if (level.size(seconds, size) > 0 || seconds == 0.0) {
                        val out = File(folder, "$name.mp4")
                        if (run(shrink(video, audio, level), out, seconds, onConvert)) {
                            parts.forEach { it.delete() }
                            return Result(listOf(out), "")
                        }
                        why = " (could not make it smaller, so the original was kept)"
                    } else {
                        why = " (already small, so it was not encoded again)"
                    }
                }
                val args = mutableListOf("-i", video.absolutePath)
                if (audio != null) args += listOf("-i", audio.absolutePath, "-map", "0:v:0", "-map", "1:a:0")
                // Copying is fast and lossless. MKV accepts codecs that MP4 does not.
                for (ext in listOf("mp4", "mkv")) {
                    val out = File(folder, "$name.$ext")
                    val faststart = if (ext == "mp4") listOf("-movflags", "+faststart") else emptyList()
                    if (run(args + listOf("-c", "copy") + faststart, out, seconds, onConvert)) {
                        parts.forEach { it.delete() }
                        return Result(listOf(out), why)
                    }
                }
            } else if (audio != null) {
                // A sound file such as mp3 is already what was wanted, so it is saved as it is.
                val out = File(folder, "$name.${audio.extension}")
                audio.renameTo(out)
                return Result(listOf(out), "")
            }
        } catch (e: Exception) {
            // Fall through and keep what was downloaded.
        }
        val kept = parts.mapIndexed { i, part ->
            val number = if (parts.size > 1) " ${i + 1}" else ""
            File(folder, "$name$number.${part.extension}").also { part.renameTo(it) }
        }
        return Result(kept, " (not converted; the downloaded file was kept)")
    }
}
