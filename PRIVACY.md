# Tornado Stream privacy policy

Last updated: 14 December 2026

Tornado Stream has no ads or analytics, and nothing is sold.

## Browser extension
- To find streams that are disguised as other files, it looks at the first few characters of what
  a page's player downloads, to see whether it is a playlist. Nothing else is read or kept.
- To find videos, it looks at the address, type and size of files that web pages load. It keeps up
  to 20 video addresses per tab in the browser's temporary storage, which is cleared when you load
  another page, close the tab or close the browser.
- It saves your quality choice in the browser.
- When you choose to download, it sends the link, and for a detected video also the page title,
  the site's address and your browser's version, to the Tornado Stream app on your own computer
  (`127.0.0.1`).
- With a download it also sends that site's cookies, so the app can open the video as your browser
  does. They go only to the app on your computer, are kept in a temporary file for that download,
  and are then deleted. The app sends them only to the sites they belong to.
- It sends nothing anywhere else.

## Windows app and Python app
- It connects to the video's website to download it, and saves the file in your Downloads folder.
- Checking for updates asks GitHub for the latest release.
- The download list is kept in `.tornado_stream_downloads.json` in your user folder: file names,
  sizes, the page and video links, and the site address and browser version sent with them. Cookies
  are never written there. Delete a download in the app to remove its entry. A stopped or failed
  download also keeps its partial data in `Downloads/TornadoStream/.working` until you delete it.
- Accounts are optional and only exist if `config.json` names a Supabase project. Then your email
  and password go to Supabase to sign you in, and each download's link, title, quality and time are
  stored there. Each account can read only its own history. The owner of that Supabase project can
  see all of it. To have your account or history deleted, ask the owner.
- A sign-in token is kept in `.tornado_stream_session.json` in your user folder until you sign out.

## Android app
- It has no accounts. It connects to the video's website, and to GitHub to update its downloader.
  Files are saved in `Download/TornadoStream`.
- Its built-in browser keeps cookies and website data on your phone, as browsers do. Clearing the
  app's storage in Android settings removes them. Searches typed in the address bar go to Google.
- When you download from it, that site's cookies are given to the downloader so it can open the
  video, kept in a temporary file, and then deleted.

## Contact
Open an issue at https://github.com/Agally2023/Tonardo-Stream/issues
