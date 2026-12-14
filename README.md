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
2. The app opens in its own window after installing. Closing the window keeps it running for the
   browser button; open the shortcut to show it again, or use **Update > Exit** to stop it.
3. In Chrome, Edge or Brave open `chrome://extensions`, turn on **Developer mode**, choose
   **Load unpacked** and select `%LOCALAPPDATA%\Programs\TornadoStream\extension`.
4. Reload your open tabs.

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
On Windows, open the app's **Update** tab and click **Download and install**. It installs without
questions, restarts, and refreshes the extension, including a copy you unzipped into Documents,
Desktop or Downloads. The extension then reloads itself; refresh video pages that were open.
On Android the tab updates the downloader engine; a new app version still has to be installed.

Merging a pull request into `main` publishes a release when the version in `updater.py` is new.
Raise it, and the matching numbers in the extension, installer and Android app (the test checks).

## Use
- A green honeycomb floats on the video that is playing. Click it and choose a quality or audio only.
- Or right-click a link or video and choose **Download this video**.
- Click the extension icon to choose the quality, or to download a video stream it detected
  on the page (MP4, HLS, DASH). Play the video first. The number on the icon counts them.

Each download from the browser opens its own window with size, speed, time left, **Cancel** and
**Open folder**. If it fails, **Copy report** gives the details to send when asking for help.

Files are saved to `Downloads/TornadoStream`.

## Limits
- Each download runs in two stages: download, then convert. Each has its own progress bar.
- DRM-protected videos do not work. For pages that need a login, use the browser button.
- In social feeds, open the post first if the wrong video or an error comes up.
- Only download videos you own or have permission to save.

## Accounts and history (Supabase)
1. Run `supabase/schema.sql` in your project's SQL editor.
2. Copy `config.example.json` to `config.json` and put in the project URL and publishable key.
3. On Windows, put `config.json` next to `TornadoStream.exe`. Restart the app, open http://127.0.0.1:8765 and create an account.

Without `config.json` the app runs with no accounts.
