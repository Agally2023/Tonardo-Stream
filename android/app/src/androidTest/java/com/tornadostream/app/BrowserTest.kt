package com.tornadostream.app

import android.content.Intent
import android.view.View
import androidx.test.core.app.ActivityScenario
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith

/** The in-app browser must find the videos on a page and show the download button. */
@RunWith(AndroidJUnit4::class)
class BrowserTest {
    private val context = InstrumentationRegistry.getInstrumentation().targetContext
    private val site = "http://10.0.2.2:8000"

    @Test fun findsVideosAndShowsTheButton() {
        val intent = Intent(context, BrowserActivity::class.java).putExtra("url", "$site/page.html")
        ActivityScenario.launch<BrowserActivity>(intent).use { scenario ->
            var found = emptySet<String>()
            var shown = false
            for (attempt in 1..60) {
                Thread.sleep(500)
                scenario.onActivity {
                    found = it.found.keys.toSet()
                    shown = it.button.visibility == View.VISIBLE
                }
                if (shown && "$site/list.txt" in found && "$site/sample.mp4" in found) break
            }
            assertTrue("button shown", shown)
            assertTrue("video file in $found", "$site/sample.mp4" in found)
            assertTrue("disguised playlist in a frame, in $found", "$site/list.txt" in found)
        }
    }
}
