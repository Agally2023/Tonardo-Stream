package com.tornadostream.app

import android.content.Context
import com.yausername.aria2c.Aria2c
import com.yausername.ffmpeg.FFmpeg
import com.yausername.youtubedl_android.YoutubeDL
import com.yausername.youtubedl_android.YoutubeDLRequest
import java.io.File
import java.util.UUID

/** Stage 1 downloads the video and audio as they are. Stage 2 converts them. */
class Engine(private val context: Context) {
    fun init() {
        YoutubeDL.getInstance().init(context)
        FFmpeg.init(context)
        Aria2c.init(context)
    }

    class Result(val files: List<File>, val note: String)

    fun download(url: String, quality: String, folder: File,
                 onDownload: (Int) -> Unit, onConvert: (Int) -> Unit): Result {
        // Some sites refuse multiple connections, so retry without turbo.
        val (parts, name) = try {
            fetch(url, quality, File(folder, "turbo"), true, onDownload)
        } catch (e: Exception) {
            fetch(url, quality, File(folder, "plain"), false, onDownload)
        }
        onDownload(100)
        val result = convert(parts, name, quality, folder, onConvert)
        onConvert(100)
        return result
    }

    private fun request(url: String, quality: String) = YoutubeDLRequest(url).apply {
        addOption("--playlist-items", "1")
        addOption("--fixup", "never") // stage 2 repairs and converts
        if (quality != "best" && quality != "audio") addOption("-S", "res:$quality")
    }

    private fun fetch(url: String, quality: String, folder: File, turbo: Boolean,
                      onDownload: (Int) -> Unit): Pair<List<File>, String> {
        folder.mkdirs()
        // Ask which formats would be chosen, then fetch each one separately.
        val ask = request(url, quality)
        ask.addOption("-f", if (quality == "audio") "bestaudio/best" else "bv*+ba/b")
        ask.addOption("--print", "%(format_id)s")
        ask.addOption("--print", "%(title).80B [%(id).20B]")
        val answer = YoutubeDL.getInstance().execute(ask).out.trim().lines()
        check(answer.size >= 2) { "No video was found on this page." }
        val ids = answer[0].trim().split("+")
        val name = answer[1].replace(Regex("""[\\/:*?"<>|%\p{Cntrl}]+"""), " ").trim()

        val get = request(url, quality)
        get.addOption("-f", ids.joinToString(","))
        get.addOption("-o", "${folder.absolutePath}/part.%(format_id)s.%(ext)s")
        get.addOption("--concurrent-fragments", 8)
        if (turbo) {
            get.addOption("--downloader", "libaria2c.so")
            get.addOption("--downloader-args", "aria2c:-x8 -s8 -k1M")
        }
        var part = -1
        YoutubeDL.getInstance().execute(get, UUID.randomUUID().toString()) { percent, _, line ->
            if (line.contains("Destination:")) part++
            if (percent >= 0) {
                onDownload(((maxOf(part, 0) * 100 + percent) / ids.size).toInt().coerceIn(0, 99))
            }
        }
        val parts = folder.listFiles().orEmpty()
            .filter { it.name.startsWith("part.") && it.extension !in listOf("part", "ytdl", "aria2") }
            .sorted()
        check(parts.isNotEmpty()) { "Nothing was downloaded." }
        return parts to "$name $quality"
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
                    if (run(args, out, seconds, onConvert)) return Result(listOf(out), "")
                }
            } else if (video != null) {
                val args = mutableListOf("-i", video.absolutePath)
                if (audio != null) args += listOf("-i", audio.absolutePath, "-map", "0:v:0", "-map", "1:a:0")
                // Copying is fast and lossless. MKV accepts codecs that MP4 does not.
                for (ext in listOf("mp4", "mkv")) {
                    val out = File(folder, "$name.$ext")
                    val faststart = if (ext == "mp4") listOf("-movflags", "+faststart") else emptyList()
                    if (run(args + listOf("-c", "copy") + faststart, out, seconds, onConvert)) {
                        return Result(listOf(out), "")
                    }
                }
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
