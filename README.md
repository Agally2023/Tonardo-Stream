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
2. Tap **Browse to a video**. Open the site, play the video, and tap the green honeycomb that
   hovers over it. You can drag it out of the way.
3. Or in another browser or video app, tap **Share**, pick **Tornado Stream**, then **Download**.

The honeycomb hovers only inside Tornado Stream's own browser: Android does not let one app see
which video another app is showing. The app shows the file size, speed and time left.
Files are saved to `Download/TornadoStream`. Keep free space of twice the video's size.
The Android app has no sign-in or history.
To install a newer build, uninstall the old one first.

## Run from source
Install Python, ffmpeg, Deno and aria2, then double-click `start.bat` or run
`pip install -U -r requirements.txt && python video_downloader.py`.

## Updating
On Windows, open **Options** and click **Check for updates**, then **Download and install**. It installs without
questions, restarts, and refreshes the extension, including a copy you unzipped into Documents,
Desktop or Downloads. The extension then reloads itself; refresh video pages that were open.
On Android the Update tab updates the downloader engine; a new app version still has to be installed.

Merging a pull request into `main` publishes a release when the version in `updater.py` is new.
Raise it, and the matching numbers in the extension, installer and Android app (the test checks).

## Use
- A green honeycomb floats on the video that is playing. Click it and choose a quality or audio only.
- Or right-click a link or video and choose **Download this video**.
- Click the extension icon to choose the quality, or to download a video stream it detected
  on the page (MP4, HLS, DASH). Play the video first. The number on the icon counts them.

The app lists every download with its size, status, time left and speed. Select one to **Stop**,
**Resume** or **Delete** it, or use **Add URL** to paste a link. Double-click a download, or start
one from the browser, to see its own window. If it fails, **Copy report** gives the details to send
when asking for help.

**Moving the button.** Drag the green button anywhere on or around the video. It stays where you put it.

**Size of downloads.** Movies in best quality are often 5 to 9 GB. The green button's first choice
uses the size set in **Options**, which starts at "Small file, 720p" (about 1.2 GB for a two-hour
film). Best quality is still in the list. The app also checks free disk space before it starts.

**Music.** Mp3 and other sound files download as they are, and the green button and the right-click
menu also appear for pages that play audio. "Audio only (MP3)" turns any video into an mp3.

**Smaller files.** Pick a "smaller file" choice when downloading, or select a finished video in the
Windows app and click **Make Smaller** (the original is kept). A two-hour film comes to about
2.4 GB at 1080p, 1.2 GB at 720p or 600 MB at 480p. Lower sizes lose some picture detail. A long
film takes a while to convert, especially on a phone. Videos that are already small are left alone.

The size is measured before downloading starts. It is exact when the site states it, and marked
"about" for long streams, which are measured from a sample of their pieces. Time left follows the
speed of the last 20 seconds.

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
