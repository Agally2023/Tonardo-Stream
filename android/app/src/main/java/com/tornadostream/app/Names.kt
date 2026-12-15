package com.tornadostream.app

/** The video's name from a page title. The same rules as naming.py in the computer app. */
object Names {
    private const val TAGS = "hd|full hd|1080p|720p|480p|2160p|4k|cam|hdcam|hdrip|webrip|web-dl|bluray|" +
        "dvdrip|hdtv|eng sub|english subtitles|with subtitles|subbed|dubbed"
    private val SEPARATOR = Regex("""\s+(?:-|–|—|\||•|·|»|::)\s+|\s*\|\s*""")
    private val LEADING = Regex("""^(?:watch|download|stream|streaming|play|see)\s+""", RegexOption.IGNORE_CASE)
    private val TRAILING = Regex("""\s+(?:online|free|online free|free online|full movie|full episode|""" +
        """full movie online|online streaming|streaming|download|watch online|in hd|$TAGS)$""",
        RegexOption.IGNORE_CASE)
    private val BRACKETED = Regex("""\s*[\[(]\s*(?:$TAGS)\s*[\])]""", RegexOption.IGNORE_CASE)
    private val SCENE = Regex("""\b(?:2160p|1080p|720p|480p|bluray|brrip|webrip|web-dl|hdrip|hdtv|dvdrip|""" +
        """x264|x265|h264|h265|hevc|aac|yify|yts|rarbg)\b.*$""", RegexOption.IGNORE_CASE)
    private val GENERIC = setOf("", "index", "master", "playlist", "video", "player", "watch", "stream",
        "embed", "movie", "movies", "films", "series", "tv", "untitled", "home", "loading", "main", "file",
        "download", "mp4", "hls")
    private val EXTENSION = Regex("""\.(?:mp4|mkv|webm|m4v|m3u8|mpd|avi|mov|ts)$""", RegexOption.IGNORE_CASE)

    private fun squash(text: String) = text.lowercase().filter { it in 'a'..'z' || it in '0'..'9' }

    private fun siteWords(host: String): List<String> {
        val labels = host.lowercase().split('.').filter { it.isNotEmpty() && it != "www" }
        val words = labels.dropLast(1).map(::squash).filter { it.length >= 3 }
        return words.ifEmpty { labels.map(::squash) }
    }

    private fun strip(text: String): String {
        var segment = text
        var before: String
        do {
            before = segment
            segment = LEADING.replace(BRACKETED.replace(segment.trim(' ', '.', '-', '_'), ""), "")
            segment = TRAILING.replace(segment, "")
        } while (before != segment)
        return segment.trim(' ', '.', '-', '_')
    }

    /** The name, or "" when the title only says something generic. */
    fun tidy(title: String?, host: String = ""): String {
        var text = EXTENSION.replace((title ?: "").trim(), "")
        if (' ' !in text && (text.count { it == '.' } >= 2 || text.count { it == '_' } >= 2)) {
            text = SCENE.replace(text.replace(Regex("""[._]+"""), " "), "")
        }
        val words = siteWords(host)
        val kept = SEPARATOR.split(text).map(::strip).filter { segment ->
            val flat = squash(segment)
            flat !in GENERIC && words.none { it.isNotEmpty() && it in flat && flat.length <= it.length + 8 }
        }
        var name = (kept.firstOrNull() ?: "").replace(Regex("""[\\/:*?"<>|%\u0000-\u001f]+"""), " ")
        name = name.trim().split(Regex("""\s+""")).joinToString(" ").take(80).trim(' ', '.')
        val flat = squash(name)
        return if (flat in GENERIC || flat.length < 2 || Regex("[0-9a-f]{8,}").matches(flat)) "" else name
    }
}
