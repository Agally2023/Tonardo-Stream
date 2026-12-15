package com.tornadostream.app

import android.content.Intent
import android.widget.TextView
import androidx.test.core.app.ActivityScenario
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith

/** The download window shows what the service reports. */
@RunWith(AndroidJUnit4::class)
class ProgressTest {
    @Test fun showsSizeSpeedAndTimeLeft() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        Status.details = "1.00 GB of 9.00 GB • 5.00 MB/s\n25 min left (finishes about 7:30 AM)"
        Status.set("Downloading 11%", 11)
        ActivityScenario.launch<ProgressActivity>(Intent(context, ProgressActivity::class.java)).use {
            it.onActivity { activity ->
                val texts = mutableListOf<String>()
                fun walk(view: android.view.View) {
                    if (view is TextView) texts.add(view.text.toString())
                    if (view is android.view.ViewGroup) (0 until view.childCount).forEach { i -> walk(view.getChildAt(i)) }
                }
                walk(activity.window.decorView)
                assertTrue(texts.toString(), texts.any { t -> "9.00 GB" in t && "25 min left" in t })
                assertTrue(texts.any { t -> t == "Downloading 11%" })
            }
        }
        assertEquals(11, Status.download)
    }
}

/** Page titles become the names of videos. */
@RunWith(AndroidJUnit4::class)
class NamesTest {
    @Test fun tidiesPageTitles() {
        val cases = listOf(
            Triple("Watch Inception (2010) Online Free - 123Movies", "123movies.to", "Inception (2010)"),
            Triple("Inception 2010 Full Movie | HD - Putlocker", "putlocker.vip", "Inception 2010"),
            Triple("Download Breaking Bad S01E02 Free Online | FMovies", "fmovies.ps", "Breaking Bad S01E02"),
            Triple("Big Buck Bunny - YouTube", "www.youtube.com", "Big Buck Bunny"),
            Triple("Born Free (1966) [HD]", "x.com", "Born Free (1966)"),
            Triple("Movie.Name.2020.1080p.WEB-DL.x264-YIFY.mp4", "", "Movie Name 2020"),
            Triple("master", "a.com", ""), Triple("index.m3u8", "a.com", ""),
            Triple("3f9a8c7d2b1e4f60", "a.com", ""),
            Triple("Watch Movies Online Free - 123Movies", "123movies.to", ""))
        for ((title, host, want) in cases) assertEquals(title, want, Names.tidy(title, host))
    }
}
