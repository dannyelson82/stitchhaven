"""StitchHaven: free test charts, drawn by code for this project.

They replace the six copyrighted chart PDFs inherited from CrossStitchHelper in CI:
each file copies the *structure* of one kind of chart PDF (type A charting-software
export, type C DMC vector chart, type E tiled-image chart) with our own design, so
every reader is still tested. Run ``python -m app.fixtures_free`` (in ``backend/``)
to write them to ``fixtures/free/``; they are dedicated to the public domain (CC0).

The design and the exact expected values come from :mod:`app.fixtures_free.design`,
so tests compare the reader's output with the truth, not with an earlier reading.
"""
