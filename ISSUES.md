# Good first issues (to open at launch)

## 1. Read prices from LG's PDFs

287 LG dryers link to a PDF, and `drw/checklinks.py` reports `pdf_unreadable` because the text is
compressed. Add an optional step that extracts text with `pdftotext` when it is installed (and falls
back to the current check when it is not), then look for euro amounts as for HTML pages.

- Keep the standard library as the only hard dependency.
- Test with a small PDF fixture in `tests/`.

## 2. Use the second URL in the parts field

About 567 records (Whirlpool, Indesit, Hotpoint, Bauknecht) put two URLs in the spare-part
availability field. `drw/normalize.py` keeps only the first. Keep both and count the field as
working if either one works.

## 3. Add a CSV download

`site/data/brands.json` exists. Write `site/data/brands.csv` with the same columns and link it from
the ranking page and from `about.html`.

## 4. Review the brand alias table

`drw/brands.py` merges names that are the same maker. Look through the brand list for other pairs
(different casing, legal names, group brands sold under one name) and add them with a source:
the maker's site or the EPREL supplier name. Group brands that are sold separately (for example
Candy and Hoover) stay apart.

## 5. Translate the site (start with German, French or Spanish)

All strings are in `drw/build.py`. Move them into a small dict per language and build
`site/<lang>/`. Keep the "declared in EPREL" wording as it is.

## 6. Show which field fails on brand pages

Brand pages give the verdict of the price link. Add a small marker per field (prices, repair
instructions, parts availability) so it is clear which one is empty, generic or broken.
