# Chart files, backups of one chart, and charts in several parts

## Open a chart file from another program

StitchHaven reads these files straight away, with no cropping steps:

- **OXS** (`.oxs`), from KG-Chart, WinStitch/MacStitch, Ursa and others;
- **PCStitch 7** (`.pat`);
- **Pattern Maker 4.8** (`.xsd`);
- **StitchHaven chart file** (`.stitchhaven`, see below).

1. On the home screen, tap **Add a chart** (or **Import** in the menu).
2. Tap **Choose a file** and pick the file.
3. StitchHaven shows the chart's name and size. Under **Please check** it lists
   anything it couldn't keep, for example a bead, a blend of two threads, or a
   non-DMC thread. Threads it can't match are kept with their colour and a name
   starting with **U** (U1, U2…) so you can see them.
4. Tap **Open the chart**.

**PDF charts made in FlossCross** (the "Pattern Keeper" PDF export) are also read
straight away: after you choose the file, the import screen shows the grid, every
thread from the key with its DMC code and name, and the chart's own symbols. Check the
**Palette** step, then save. This works for older FlossCross charts too, where the
symbols are small pictures.

**PDF charts with a table key** ("Symbol, Strands, Type, Number, Color", as PCStitch
makes them) are read too, even when the PDF was re-saved by another program. Blends
(two threads in one needle) come across as one colour, shown as **823 + 3799** in the
palette. So are charts whose key reads "Symbol, No. color, No. of threads", and charts
whose rulers count outwards from the centre.

**PDF charts from Cross Stitch Pro and MacStitch** are read the same way, and so are
one-page charts with the key beside the grid where the key shows each symbol as a
small picture. StitchHaven matches those pictures to the chart's symbols by their shape
and colour, so check the **Palette** step.

**PDF charts drawn as coloured squares** (each stitch a square in its thread's colour,
with a key of thread numbers and colour swatches) are read too, on one page for now.
StitchHaven matches each square to the key by colour, so check the **Palette** step:
every thread should have its right number.

**Which DMC threads are known.** Every reader (PDFs, photos, chart files and Pattern
Keeper screenshots) knows all 525 DMC stranded cotton colours, including the newer
01–35, however the chart writes them: `310` or `DMC 310`, `White` or `Blanc`,
`Snow White`, `5200` or `B5200`, `Ecru`, `1` or `01`. DMC's special threads are known
too:

- **Light Effects** (`E321`…), **Étoile** (`C310`…), **Satin** (`S310`…),
  **Diamant** (`D168`…), **Diamant Grandé** (`G3821`…) and the old **Rayon** threads
  (`30310`…): shown in the colour of the cotton with the same number. The import says
  the colour is approximate.
- **Variegated** (48–126), **Color Variations** (4000s), **Coloris** (4500s),
  **Metallic Pearl Cotton** (5282, 5283) and **Tapestry wool** (7000s): shown grey
  unless the chart file gives a colour (variegated threads change colour along the
  thread).

To fix how a stranded cotton colour looks on screen, see **Check colours against your
real threads** in the threads guide.

Older PCStitch or Pattern Maker versions aren't read yet. In that program, save or
export the chart as **OXS** or **PDF** and import that instead.

## Save one chart with its progress (.stitchhaven)

Use this to move a chart to another StitchHaven, or to keep a copy of one chart.

1. Open the chart, then go to **Stats**.
2. Tap **Export (.stitchhaven)**. The file has the chart, your marks and the history
   behind your statistics.
3. To open it again, import it like any chart file (above). It always becomes a new
   chart; nothing is replaced.

**Export (.oxs)** on the same screen makes a file other cross-stitch programs can open
(the chart only, without your progress).

## A chart in several PDFs, or a stitch-along

1. Import the first file (for example the top-left page set) as usual.
2. Import each other file the same way. Each one shows up in the library for now.
3. Open the first chart, tap **Back**, then **Stats**.
4. Under **Parts of this chart**, tap **Add a part**.
5. Pick the part, then where it goes: **To the right of the chart**, **Below the
   chart**, or **At a column and row** (the column and row where the part's top-left
   square goes; the first square is column 1, row 1).
6. Tap **Add**. The part joins this chart and leaves the library.

Your progress never moves, and squares that are already in the chart are never
changed. If pages overlap, StitchHaven keeps what was there and tells you how many
squares overlapped.

**Tip:** if you stitch on more than one device, let them sync (open the app on each,
online) before adding a part.
