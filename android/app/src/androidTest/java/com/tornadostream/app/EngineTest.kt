package com.tornadostream.app

import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File

/** Downloads and converts sample videos served by the computer running the emulator. */
@RunWith(AndroidJUnit4::class)
class EngineTest {
    private val context = InstrumentationRegistry.getInstrumentation().targetContext
    private val site = "http://10.0.2.2:8000"

    private fun check(source: String, quality: String, extension: String) {
        val folder = File(context.cacheDir, "test-${System.nanoTime()}")
        val engine = Engine(context)
        engine.init()
        var converted = 0
        var size = 0L
        var exact = false
        val result = engine.download(Source("$site/$source"), quality, folder, {}, { converted = it },
            { size = it.total; exact = it.exact })
        assertTrue("size before download", size > 1000)
        assertTrue("size is exact", exact)
        assertEquals("", result.note)
        assertEquals(1, result.files.size)
        assertEquals(extension, result.files[0].extension)
        assertTrue(result.files[0].length() > 1000)
        assertEquals(100, converted)
    }

    @Test fun mergesSeparateVideoAndAudio() = check("split.mpd", "best", "mp4")

    @Test fun makesTheFileSmaller() {
        val folder = File(context.cacheDir, "test-${System.nanoTime()}")
        val engine = Engine(context)
        engine.init()
        var size = 0L
        val result = engine.download(Source("$site/heavy.mp4"), "smallest", folder, {}, {},
            { size = it.total })
        assertEquals("", result.note)
        assertTrue("$size became ${result.files[0].length()}", result.files[0].length() < size / 2)
    }

    @Test fun savesMusicAsItIs() = check("song.mp3", "best", "mp3")

    @Test fun makesMp3() = check("sample.mp4", "audio", "mp3")

    @Test fun repairsStreams() = check("index.m3u8", "best", "mp4")

    @Test fun readsStreamsDisguisedAsText() = check("list.txt", "best", "mp4")
}
