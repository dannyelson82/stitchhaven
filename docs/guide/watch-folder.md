# Watch folder: charts imported from a folder

Put chart PDFs and pictures (PNG or JPEG) in a folder on your server, for example
your `charts` share. StitchHaven finds new ones by itself and reads them, ready for you
to check. It never changes, moves or deletes your files.

## Set it up (once, on the server)

1. On your Unraid server, open the **Docker** tab.
2. Click the StitchHaven icon and choose **Edit**.
3. Click **Show more settings**.
4. In **Charts watch folder**, pick the folder that holds your charts (for example
   `/mnt/user/charts/`).
5. Click **Apply**. StitchHaven restarts.

StitchHaven only reads this folder; it can't change it.

## Import the charts it finds

1. Copy charts into the folder, from any computer that can reach the share. Folders
   inside it are fine (`Christmas/robin.pdf`).
2. In StitchHaven, tap **Import**. Under **From your watch folder** you see every new
   chart. StitchHaven looks every 5 minutes; an admin can tap **Look now** to look
   straight away. While a chart is being read it says **Reading…**.
3. Tap **Check and import** next to a chart. It opens in the usual import steps, with
   the grid and the thread key already read. Check it, then finish as for any import.
4. Don't want one? Tap **Remove**. It leaves the list; the file stays in the folder.

Good to know:

- Each file is imported once, even if you rename it, move it or copy it in again.
- A file that has just been copied waits for the next look (a minute later), so a
  big PDF is never read half-copied.
- Charts from the watch folder belong to the first admin account. To give one to
  someone else, import it, then use **Share with…** in the chart's menu.
- Files bigger than the upload limit (40 MB) and files that aren't charts are skipped.
