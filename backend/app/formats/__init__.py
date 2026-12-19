"""StitchHaven: chart file formats (phase 0.3).

Every reader produces a :class:`~app.formats.chart.ChartData`; one function
(:func:`~app.formats.chart.persist_chart`) turns it into a pattern, and one
(:func:`~app.formats.chart.load_chart`) reads a pattern back for the writers.
"""
