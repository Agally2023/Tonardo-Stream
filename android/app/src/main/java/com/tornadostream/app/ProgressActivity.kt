package com.tornadostream.app

import android.app.Activity
import android.os.Bundle
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.widget.Button
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.TextView

/** The download window: status, size, speed and time left, with Stop. Also opens from the notification. */
class ProgressActivity : Activity() {
    private var listener: (() -> Unit)? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setTitle("Tornado Stream download")
        val pad = (16 * resources.displayMetrics.density).toInt()
        val status = TextView(this).apply { textSize = 16f }
        val details = TextView(this).apply { setPadding(0, pad / 2, 0, pad / 2) }
        fun bar() = ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal).apply { max = 100 }
        val download = bar()
        val convert = bar()
        val stop = Button(this).apply { text = "Stop"; setOnClickListener { Status.cancel() } }
        val close = Button(this).apply { text = "Close"; setOnClickListener { finish() } }
        setContentView(LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(pad, pad, pad, pad)
            addView(status, MATCH_PARENT, WRAP_CONTENT)
            addView(details, MATCH_PARENT, WRAP_CONTENT)
            addView(TextView(context).apply { text = "1. Download" })
            addView(download, MATCH_PARENT, WRAP_CONTENT)
            addView(TextView(context).apply { text = "2. Convert" })
            addView(convert, MATCH_PARENT, WRAP_CONTENT)
            addView(LinearLayout(context).apply {
                addView(stop, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
                addView(close, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
            })
        })
        val show = {
            status.text = Status.message
            details.text = Status.details
            download.progress = Status.download
            convert.progress = Status.convert
            stop.visibility = if (Status.busy) View.VISIBLE else View.GONE
        }
        listener = { runOnUiThread(show) }
        Status.listener = listener
        show()
    }

    override fun onDestroy() {
        if (Status.listener === listener) Status.listener = null
        super.onDestroy()
    }
}
