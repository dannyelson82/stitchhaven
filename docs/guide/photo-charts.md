# Importing a chart from a photo or a scan

StitchHaven can read a chart from a photo of a printed page, a scan, or a PDF that is
only a scan. It finds the grid, sorts the squares by symbol (or by colour on colour
charts), and fills in the usual import screens for you to check. It doesn't use AI
and nothing leaves your server.

## Take a good picture

- One chart page at a time, filling most of the photo.
- From straight above, in even light, without shadows across the grid.
- Sharp enough to read every symbol. If StitchHaven says the squares are small, take a
  closer photo.
- The whole grid of that page must be in the picture, with a little paper around it.
- If the key (the list of symbols and thread numbers) is on the same page, include it:
  StitchHaven reads it and fills in the thread numbers for you. If it's on another page,
  take a separate photo of it (see step 5). A scanned PDF's other pages are searched
  for the key by themselves.

## Steps

1. Tap **Import** and choose the photo or scan (JPEG, PNG or PDF).
2. Wait a few seconds. The box at the top says **Automatic detection: type D** and what
   was found, for example "Found a grid of 60 × 80 squares and 14 different symbols".
3. Check the grid size against the chart. Tap **Continue**.
4. In **Palette**, every symbol found is listed with a picture of it from your photo.
   If the key was in the picture, the box at the top says how many symbols got their
   DMC number from it, and those rows already have their **Code**, name and colour.
   Check each one against the key. Rows StitchHaven wasn't sure about are left as
   Symbol 1, Symbol 2, …: look each one up in the key and type its DMC code in
   **Code**. The name fills in by itself.
5. If the key is in another photo: at the top of **Palette**, tap **Is the chart's key in
   another photo?**, then **Choose photos of the key**, pick the photo (or several), and
   tap **Read the key**. The symbols that had no number get one; numbers you already
   typed stay as they are.
6. If the chart is in more than one photo (a big chart in close-ups, or one photo per
   page): at the top of **Palette**, tap **Is the chart in more than one photo?**, then
   **Choose photos of the other parts**, pick the other photos, and tap **Join the
   photos**. For a scanned PDF with several pages, just tap **Join the pages**.
   - A small map shows where each photo sits in the chart. Check the seams.
   - If a photo is off by a square, choose it under **Photo** and move it with the
     arrow buttons.
   - A photo with a dashed red outline didn't overlap another clearly. Choose it, type
     the chart **Row** and **Column** where its top-left square goes, and tap
     **Place**.
   - Do this before step 7: moving photos after merging or splitting groups isn't
     possible.
7. Check the groups: tap **Check the symbol groups** at the top of **Palette**. Each row
   shows a strip of squares from your photo that were read as the same symbol.
   - If a row mixes two different symbols, tap **Split in two**. The second symbol gets
     a row of its own; type its DMC code in **Code**.
   - If two rows are the same symbol, open **Merge into…** on one of them, choose the
     other row, and tap **Merge**.
8. Squares StitchHaven isn't sure about are marked. Step through them and fix any that
   are wrong, using the original picture next to the grid.
9. Tap **Continue**, check the summary, and save.

Good to know:
- On colour charts, colours in a photo are only approximate. The thread numbers come
  from the key, not from the colours.
- StitchHaven only fills in a number when the key's symbol clearly matches. When two
  symbols look too alike in the photo, it leaves both for you rather than guess.
- A very pale thread printed with no symbol looks the same as empty fabric. Paint those
  squares in by hand.
- For a chart in several photos: take every photo the same way up, and let neighbouring
  photos overlap by a few rows or columns. Then they join by themselves. Where photos
  overlap, the sharpest, closest view of each square is used. Squares two photos read
  differently are marked so you can check them.
