# 0028: Every fabric type and count

- Status: accepted
- Date: 2026-12-21

## Context
Create offered five fixed counts (11, 14, 16, 18 ct and 28 ct over 2). The owner asked
for 25 ct (over 1 and over 2), then for every fabric type and every Aida. The fabric
colour list (`app/data/fabrics.csv`) mixed colour and type, and the server accepted
eight counts with no check that the count suits the fabric.

## Decision
- A catalogue of fabric kinds in `app/create/fabric_kinds.py`, each with the counts the
  main makers sell (Zweigart, Wichelt, DMC, Charles Craft, Mill Hill, Darice) and
  whether it can be stitched over two threads: Aida 6–20 (with Extra Fine, Rustico,
  Vintage and Fiddler's Cloth as Aida colours), Hardanger 22, evenweave 20–36, linen
  25–46, plastic canvas 7/10/14, perforated paper 14/18, waste canvas 10/14/16, Binca 6
  and Klostern 7. Served at `GET /create/fabric-kinds`.
- Create asks for **Fabric type**, then **Count**, then (evenweave, linen, Hardanger)
  **Over 1 thread** or **Over 2 threads**. The server refuses a count or "over two" the
  kind doesn't have. Requests without a kind (older clients) accept any count sold.
- The kind is saved on the chart (`fabric_type`) and named in exports ("28 count
  evenweave over two").
- Colours stay separate from kinds; 18 more were added (Aida shades, Hardanger, paper,
  clear canvas). The kind's own colours are listed first.
- Counts are whole numbers: half counts (8.5 waste canvas, 5.5 Binca) round to the
  nearest listed count.

## Consequences
- Imported charts keep their free count box (1–64); setting their fabric type and
  "over two" after import is not done yet.
