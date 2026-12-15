package com.tornadostream.app

import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.util.concurrent.Callable
import java.util.concurrent.Executors

/** How big a download will be. The same method as sizing.py in the computer app. */
object Sizing {
    private const val SAMPLE = 60 // streams with more pieces than this are measured from a spread
    private class Piece(val url: String, val seconds: Double, val size: Long)

    private fun open(url: String, headers: Map<String, String>) =
        (URL(url).openConnection() as HttpURLConnection).apply {
            connectTimeout = 15_000
            readTimeout = 15_000
            setRequestProperty("Accept-Encoding", "identity")
            headers.forEach { (name, value) -> setRequestProperty(name, value) }
        }

    /** Asks a server for one file's size without downloading it. */
    private fun ask(url: String, headers: Map<String, String>): Long {
        for (method in listOf("HEAD", "GET")) {
            val size = runCatching {
                val connection = open(url, headers)
                connection.requestMethod = method
                if (method == "GET") connection.setRequestProperty("Range", "bytes=0-0")
                val code = connection.responseCode
                val whole = connection.getHeaderField("Content-Range")?.substringAfter('/')?.toLongOrNull()
                val length = connection.getHeaderField("Content-Length")?.toLongOrNull()
                connection.disconnect()
                if (code in 200..299) whole ?: length.takeIf { code == 200 } ?: 0L else 0L
            }.getOrDefault(0L)
            if (size > 0) return size
        }
        return 0
    }

    private fun pieces(all: List<Piece>, headers: Map<String, String>): Pair<Long, Boolean> {
        if (all.isEmpty()) return 0L to false
        if (all.all { it.size > 0 }) return all.sumOf { it.size } to true
        val step = maxOf(1.0, all.size.toDouble() / SAMPLE)
        val chosen = (0 until minOf(SAMPLE, all.size)).map { all[(it * step).toInt()] }
        val pool = Executors.newFixedThreadPool(8)
        val sizes = try {
            pool.invokeAll(chosen.map { p -> Callable { if (p.size > 0) p.size else ask(p.url, headers) } })
                .map { it.get() }
        } finally {
            pool.shutdown()
        }
        val measured = chosen.indices.filter { sizes[it] > 0 }
        if (measured.size < chosen.size / 2.0) return 0L to false
        val sum = measured.sumOf { sizes[it] }
        if (measured.size == all.size) return sum to true
        val seconds = measured.sumOf { chosen[it].seconds }
        val total = all.sumOf { it.seconds }
        // By playing time, as pieces differ in length.
        return (if (seconds > 0 && total > 0) (sum / seconds * total).toLong()
                else sum / measured.size * all.size) to false
    }

    private fun playlist(url: String, headers: Map<String, String>): List<Piece> {
        val connection = open(url, headers)
        val text = connection.inputStream.bufferedReader().use { it.readText() }
        val base = connection.url
        val found = mutableListOf<Piece>()
        var seconds = 0.0
        var length = 0L
        for (line in text.lines().map { it.trim() }) {
            if (line.startsWith("#EXTINF:")) {
                seconds = line.substring(8).substringBefore(',').toDoubleOrNull() ?: 0.0
            } else if (line.startsWith("#EXT-X-BYTERANGE:")) {
                length = line.substringAfter(':').substringBefore('@').toLongOrNull() ?: 0
            } else if (line.isNotEmpty() && !line.startsWith("#")) {
                found.add(Piece(URL(base, line).toString(), seconds, length))
                seconds = 0.0
                length = 0
            }
        }
        return found
    }

    /** (bytes, exact) for one chosen video or audio format, as described by yt-dlp. */
    private fun format(f: JSONObject, duration: Double, extra: Map<String, String>): Pair<Long, Boolean> {
        val headers = mutableMapOf<String, String>()
        f.optJSONObject("http_headers")?.let { h -> h.keys().forEach { headers[it] = h.getString(it) } }
        headers.putAll(extra)
        headers.remove("Accept-Encoding")
        val url = f.optString("url")
        val size = runCatching {
            val fragments = f.optJSONArray("fragments")
            if (fragments != null) {
                val base = URL(f.optString("fragment_base_url").ifEmpty { url })
                pieces((0 until fragments.length()).map {
                    val p = fragments.getJSONObject(it)
                    Piece(p.optString("url").ifEmpty { URL(base, p.optString("path")).toString() },
                        p.optDouble("duration", 0.0), p.optLong("filesize", 0))
                }, headers)
            } else if (f.optString("protocol").startsWith("m3u8")) {
                pieces(playlist(url, headers), headers)
            } else {
                ask(url, headers).let { it to (it > 0) }
            }
        }.getOrDefault(0L to false)
        if (size.first > 0) return size
        // The site would not say, so use what it advertises, or bit rate times length.
        val stated = f.optLong("filesize", 0)
        if (stated > 0) return stated to true
        val approx = f.optLong("filesize_approx", 0)
        return (if (approx > 0) approx else (f.optDouble("tbr", 0.0) * 125 * duration).toLong()) to false
    }

    /** Total bytes of all chosen formats (0 if unknown), and whether that figure is exact. */
    fun measure(formats: List<JSONObject>, duration: Double, headers: Map<String, String>): Pair<Long, Boolean> {
        val results = formats.map { format(it, duration, headers) }
        if (results.any { it.first <= 0 }) return 0L to false
        return results.sumOf { it.first } to results.all { it.second }
    }

    fun readable(size: Long) = when {
        size >= 1_000_000_000 -> "%.2f GB".format(size / 1e9)
        size >= 1_000_000 -> "%.2f MB".format(size / 1e6)
        else -> "%.0f KB".format(size / 1e3)
    }
}

/** Average speed over the last 20 seconds, which holds steady enough to predict with. */
class Speed {
    private val samples = ArrayDeque<Pair<Long, Long>>() // (milliseconds, bytes)

    /** Returns bytes per second, and the seconds left when they can be told. */
    fun update(got: Long, total: Long, now: Long): Pair<Long, Long?> {
        if (samples.isNotEmpty() && got < samples.last().second) samples.clear()
        samples.addLast(now to got)
        while (samples.size > 2 && now - samples[1].first >= 20_000) samples.removeFirst()
        val (start, first) = samples.first()
        if (now - start < 1000) return 0L to null
        val rate = (got - first) * 1000 / (now - start)
        return rate to if (rate > 0 && total > got) (total - got) / rate else null
    }
}
