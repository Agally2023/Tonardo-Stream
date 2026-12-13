# Tornado Stream

A local downloader (built on yt-dlp) with a browser extension that shows a download button on videos.

## Download
From the [latest release](https://github.com/Agally2023/Tonardo-Stream/releases/latest):

| File | For |
|---|---|
| `TornadoStream-Setup.exe` | Windows 10 or 11 (64-bit). Everything is included. |
| `TornadoStream.apk` | Android 10 or newer |
| `TornadoStream-extension.zip` | The extension for Chrome, Edge, Brave, Opera and Vivaldi |
| `TornadoStream-firefox.zip` | The extension for Firefox 140 or newer |

## Windows
1. Run `TornadoStream-Setup.exe`. It is not code-signed, so Windows may warn you:
   choose **More info**, then **Run anyway**.
2. Play a video in Chrome, Edge, Brave, Firefox, Opera or Vivaldi. A green honeycomb floats over
   it. Click it and choose a quality or audio only. No browser extension is needed.
3. To close the app, click the honeycomb and choose **Exit Tornado Stream**.

The app finds the video by watching the browser window for movement, and reads the page's address
from the address bar. It does not save or send what it sees on screen. If the video is paused, the
button sits at the top right of the page on known video sites.

### Optional browser extension
It places the button more exactly and can catch streams that the page address does not work for.
Use it instead of the floating app button, not as well, or you will see two.
In Chrome, Edge or Brave open `chrome://extensions`, turn on **Developer mode**, choose
**Load unpacked** and select `%LOCALAPPDATA%\Programs\TornadoStream\extension`.
The app must be running for the extension to work.

## Firefox
To try it, open `about:debugging#/runtime/this-firefox`, choose **Load Temporary Add-on** and pick
`TornadoStream-firefox.zip`. It is removed when Firefox closes.

To keep it installed, Mozilla has to sign it: upload the zip at
[addons.mozilla.org](https://addons.mozilla.org/developers/), choose to distribute it on your own,
and open the signed `.xpi` it gives back in Firefox.

[Privacy policy](PRIVACY.md)

## Android
1. Open `TornadoStream.apk` on the phone and allow installing from that source.
2. In your browser or video app, tap **Share** and pick **Tornado Stream**, then **Download**.

Phone browsers such as Chrome do not take extensions, so Share does that job.
Files are saved to `Download/TornadoStream`. The Android app has no sign-in or history.
To install a newer build, uninstall the old one first.

## Run from source
Install Python, ffmpeg, Deno and aria2, then double-click `start.bat` or run
`pip install -U -r requirements.txt && python video_downloader.py`.

## Updating
Video sites change often. The Android app updates its downloader itself. For Windows, open
**Actions > Build apps > Run workflow** on GitHub and install the new build, or publish a new release.

## Use
- A green honeycomb floats on the video that is playing. Click it and choose a quality or audio only.
- Or right-click a link or video and choose **Download this video**.
- Click the extension icon to choose the quality, or to download a video stream it detected
  on the page (MP4, HLS, DASH). Play the video first. The number on the icon counts them.

Files are saved to `Downloads/TornadoStream`.

## Limits
- DRM-protected and most login-only videos do not work.
- In social feeds, open the post first if the wrong video or an error comes up.
- Only download videos you own or have permission to save.

## Accounts and history (Supabase)
1. Run `supabase/schema.sql` in your project's SQL editor.
2. Copy `config.example.json` to `config.json` and put in the project URL and publishable key.
3. On Windows, put `config.json` next to `TornadoStream.exe`. Restart the app, open http://127.0.0.1:8765 and create an account.

Without `config.json` the app runs with no accounts.
