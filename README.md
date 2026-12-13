# Tornado Stream

A local downloader (built on yt-dlp) with a browser extension that shows a download button on videos.

## Download
Get `tornado-stream.zip` from the [latest release](https://github.com/Agally2023/Tonardo-Stream/releases/latest), unzip it, then follow the setup below.

## Setup
1. Install Python, [ffmpeg](https://ffmpeg.org/download.html) and [Deno](https://deno.com/). For turbo speed, also install [aria2](https://aria2.github.io/).
   On Windows: `winget install aria2.aria2 Gyan.FFmpeg DenoLand.Deno`
2. Start the app: double-click `start.bat` on Windows, or run
   `pip install -U -r requirements.txt && python video_downloader.py`. Keep it running.
3. In Chrome, Edge or Brave open `chrome://extensions`, turn on **Developer mode**,
   choose **Load unpacked** and select the `extension` folder.
4. Reload your open tabs.

## Use
- Hover over a video and click **Download video**.
- Or right-click a link or video and choose **Download this video**.
- Click the extension icon to choose the quality.

Files are saved to `Downloads/TornadoStream`.

## Limits
- DRM-protected and most login-only videos do not work.
- In social feeds, open the post first if the wrong video or an error comes up.
- Only download videos you own or have permission to save.

## Accounts and history (Supabase)
1. Run `supabase/schema.sql` in your project's SQL editor.
2. Copy `config.example.json` to `config.json` and put in the project URL and publishable key.
3. Restart the app, open http://127.0.0.1:8765 and create an account.

Without `config.json` the app runs with no accounts.
