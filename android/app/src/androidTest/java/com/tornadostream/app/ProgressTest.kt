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
