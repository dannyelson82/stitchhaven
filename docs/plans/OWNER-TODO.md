# Things only Danny can do

Each item says why, the exact steps, and what it unblocks. Tick them off by telling
Claude "done" in the StitchHaven session.

## 1. Let this machine upload CI files to GitHub: **done 19 Dec 2026**

**Why:** GitHub refuses the first upload of StitchHaven because the GitHub login on
vibe-code-haven doesn't have the `workflow` permission (needed for any change under
`.github/workflows/`, and CrossStitchHelper's history contains such files). All work is
saved locally until this is fixed.

**Steps:**
1. In the Claude Code session on vibe-code-haven, type:
   `! gh auth refresh -h github.com -s workflow`
2. It shows a one-time code and a link (`https://github.com/login/device`). Open the link
   on your Mac or phone, sign in to GitHub, type the code, and click **Authorize**.
3. Tell Claude: "workflow permission done, push StitchHaven".

**Unblocks:** pushing `main` and the phase branches, CI runs, pull requests, the `edge`
image, and everything below that needs the image.

## 2. Make the StitchHaven image public: **done** (it was public on first publish, 19 Dec 2026)

**Why:** GitHub creates a new container package as private; Unraid can't download a
private image without a login.

**Steps:**
1. Open https://github.com/users/dannyelson82/packages/container/stitchhaven/settings
2. Scroll to **Danger Zone** → **Change visibility** → **Public**, type `stitchhaven`,
   confirm.

## 3. Install StitchHaven on Tower (after 1 and 2)

**Why:** Claude isn't allowed to create or start containers.

**Steps:**
1. Unraid → **Docker** → **Add Container**.
2. **Template**: paste
   `https://raw.githubusercontent.com/dannyelson82/stitchhaven/main/unraid/stitchhaven.xml`
   (if the field only offers a list, fill the fields by hand from that file).
3. Change **Repository** to `ghcr.io/dannyelson82/stitchhaven:edge` until the first
   release exists (then `latest`).
4. Check port **7373** is free (it was in November) and **Config** is
   `/mnt/user/appdata/stitchhaven`. Click **Apply**.
5. Open the **Web UI** straight away and create the admin account.

## 4. HTTPS with Tailscale Serve (for offline use on iPhone/iPad)

Follow `docs/guide/remote-access.md` → "Recommended: Tailscale Serve". Then put the
address from the StitchHaven log into **Trusted proxies**.

## 5. iPhone and iPad check for phase 0.1 (pending)

Do this after item 3 (and 4 for the offline parts). Takes about 10 minutes.

1. On iPhone, open StitchHaven in Safari, sign in. You should see your library with the
   demo pattern if seeded, or an empty library.
2. **Share** → **Add to Home Screen** → **Add**. Open it from the icon: the teal heart
   icon, name "StitchHaven".
3. Open a chart, mark about 10 stitches. Close the app, reopen: still marked.
4. Turn on Airplane Mode, mark 5 more stitches, close and reopen the app: still marked.
   Turn Airplane Mode off, wait 10 seconds.
5. On iPad, sign in and open the same chart: all 15 stitches are marked.
6. On iPad, pinch and pan around the biggest chart for a while: it should stay smooth and
   no stitches should get marked by accident.
7. In Settings → Account, tap **Sign out**: you get the sign-in screen.
Tell Claude what happened (or send screenshots of anything odd).

## 6. Decide about the six inherited test PDFs: **done 22 Dec 2026** (removed, see ADR 0036)

**Why:** CrossStitchHelper keeps six real chart PDFs (five from DMC, one from
LaserArtsDesigns) in `fixtures/`, and its tests use them. They came with the fork and
are already public in the original repository. Your rule is "no copyrighted charts in
the repo".

**Options:** (a) keep them, as upstream does (current state); (b) remove them from
StitchHaven's files (history still has them) and run those tests only on vibe-code-haven
with copies in the test folder. Tell Claude a or b.

## 7. Test files for later phases

Put these in the test folder `stitchhaven-testcharts` on the `vibe-code` share (on the
Mac: `~/Code/stitchhaven-testcharts`). They never go into the repo.

| What | Folder | Needed for |
|---|---|---|
| DMC colour card with real thread samples (physical) | — | Phase 0.5 calibration check |
| 4 test photos: a pet, a face, a cartoon or logo, a landscape with sky | `photos/` | Phase 0.6 "Done when" (**received 21 Dec**: 7 pictures, results in progress.md. Still welcome: a real photo of a pet, for fur and pet eyes) |
| 5–10 designer PDF charts you own | `designer-charts/` | Phases 0.6–0.7, 0.9 |
| An Android phone or tablet with Pattern Keeper | — | Phases 0.7–0.8 |
| A WinStitch/MacStitch "Export to PDF for Pattern Keeper" sample | `pk-exports/` | No longer needed: one of the inherited test PDFs is that export, and its header names are used |
| A FlossCross "Pattern Keeper" PDF export | `pk-exports/` | **Done 20 Dec 2026**: received, reads with every square right. More FlossCross charts, especially one with half stitches or backstitch, or over several pages, would still help |
| 3–5 phone photos of single printed chart pages (symbol and colour charts; one at an angle, one in poor light, one slightly out of focus) | `chart-photos/` | Phase 0.9 photo import: checks on real pictures. **Also decides two AI features** (ADR 0032): they are only added if your real photos show squares read wrong |
| 1–2 scans of a chart page (image or PDF) | `chart-photos/` | Phase 0.9 scan import |
| One chart photographed in overlapping parts from different angles, including one steep shot | `photo-sets/<chart name>/` | Joining several photos into one chart |
| A chart over several pages, one photo per page | `photo-sets/<chart name>/` | Multi-page photo import |
| Progress export files from Markup R-XP, Cross Stitch Saga, StitchHub, Evenweave | `progress-samples/` | Phase 0.8 file importers (**pending**; screenshot and paper-photo import work without them). For each app: the chart file, its progress export, and a screenshot of that app's per-colour "done" counts. **Pattern Keeper: done 20 Dec 2026** (received and working). A Pattern Keeper file with half stitches or backstitch marked would still help |

## 8. Turn on AI in StitchHaven (phase 0.10, optional)

**Why:** your Ollama on Tower is running again (thank you) and already has the models,
except the fast "instruct" edition of the picture model. AI is optional: StitchHaven
works fully without it.

After updating StitchHaven:
1. Open StitchHaven → **Settings** → **AI (optional)**.
2. Tap **Ollama**. In **Server address** type `http://` followed by Tower's address
   and `:11434` (the address is in LOCAL_NOTES; Claude can tell you).
3. Tap **Save**, then **Check connection**.
4. Next to **Not on the server yet: qwen3-vl:4b-instruct**, tap **Download**. Wait about
   five minutes, then tap **Check connection** again until it says **Both chosen models
   are ready**.
5. Tap **Test on a sample** to see it work.

## 9. Try real chart files (phase 0.3 check, pending)

**Why:** the OXS, PCStitch and Pattern Maker readers and the "parts" feature were
tested only with tiny made-up files. A real chart is the real test.

Put any of these you own in `stitchhaven-testcharts/designer-charts/` (they never go
into the repo), then tell Claude:
1. An `.oxs` file exported from any program (WinStitch, KG-Chart, Ursa…).
2. A PCStitch `.pat` or Pattern Maker `.xsd` file, if you have one.
3. A chart that comes as **3 or more PDF files** (one per part of the picture), or two
   months of a stitch-along. This checks the roadmap item "a 3-file PDF chart imports
   into one project; a later part 4 adds to it without changing progress".

Claude will import them, compare with the original, and fix what's wrong.

## 10. iPhone and iPad check for phases 0.2 to 0.5 (pending)

**Why:** everything below passed automatic tests in a desktop browser, but only a real
iPhone and iPad show how it feels and how the colours look. About 20 minutes. Do it
after item 3, with the newest version installed.

1. **Look (0.2):** the screens look like the approved design; Evening theme in Settings:
   highlight DMC 310 on a chart, its squares are easy to see.
2. **Gestures (0.2/0.4):** pinch and pan a lot on the big chart: nothing gets marked.
   Hold a finger still on a square: the 10×10 block fills. With an Apple Pencil, the
   pencil marks and your finger only moves.
3. **Parking (0.4):** on the iPhone, tap **Park** then a square. Within a few seconds a
   dot shows on the same chart on the iPad.
4. **Day stats (0.4):** stitch a little after midnight; the next morning **Stats → By
   day** counts it for the evening before.
5. **Colours (0.5):** True Tone and Night Shift off. **Threads → Colours**, tap a
   thread you own and compare. Fix it if needed and save: the chart shows the new
   colour. Tell Claude which colours were far off.
6. **Shopping (0.5):** add a few threads you own in **My stash**; check the shopping
   list looks sensible for one of your charts.

Tell Claude what happened (screenshots of anything odd help).

## 11. Try user accounts on iPhone or iPad (pending)

After the new version is installed (Docker tab → StitchHaven → **Force update**).
About 10 minutes.

1. Settings → **People** → **Add a person**: add a test person, or make an
   **Invite link** and open it on another device.
2. On that device, sign in as the new person: the library is empty.
3. On your device, tap **⋯** on a chart → **Share with…** → their name.
4. On their device, the chart appears with "Shared by" and your name. Mark a few
   stitches: your copy doesn't change.
5. Settings → People → tap their name → **Remove…** → **Remove and delete their
   charts** to tidy up.

Tell Claude what happened.

## 12. Check the new editor and downloads (phase 0.7, pending)

After the new version is installed (Docker tab → StitchHaven → **Force update**).
About 20 minutes, plus printing.

1. **Symbol test sheet:** Settings → **Chart symbols** → **Symbol test sheet** (Letter
   or A4). Print at 100 % ("actual size", not "fit to page"). Look at the 14 count and
   18 count blocks at arm's length and circle any two symbols you can't tell apart.
2. **Pattern Keeper (needs an Android phone or tablet with Pattern Keeper):** open a
   chart → **Statistics** → **PDF for Pattern Keeper**. Send the file to the Android
   device and import it in Pattern Keeper. It should open with every colour in the key
   and no fixing by hand.
3. **Print PDF:** same place → **PDF to print**. Check the cover, the page map and
   that pages overlap by two rows.
4. **Editor on iPad:** open a chart you've started → **Statistics** → **Edit chart**.
   Draw a few squares with the **Pencil**, try **Undo**, then **Save**. It should say
   how many of your marked stitches change; everything else stays marked.

Tell Claude what happened, and which symbols (if any) you circled.

## 13. Decide about shared progress on one chart (phase 0.11, optional): **yes, 22 Dec 2026** (being built)

**Why:** the plan lists "multi-user progress if wanted". Today each person has their own
charts and their own marks; a chart shared with someone (**Share**) is their own copy.
Shared progress would let two people mark stitches on the same chart and see each
other's marks.

**Steps:** tell Claude "yes, shared progress" or "no shared progress". Nothing else to
do. If yes, it becomes its own piece of work after you say so.

## 14. Open StitchHaven to the internet (at the end of the build)

**Why:** connectors added on the claude.ai website reach StitchHaven from the internet,
which needs OAuth sign-in and a safe way in. You said to do this at the end. Nothing to
do now; Claude will ask before anything is opened.
