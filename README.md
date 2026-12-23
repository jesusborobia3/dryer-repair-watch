# dryer-repair-watch

Open ranking, brand by brand, of what tumble dryers declare in the EU product database
[EPREL](https://eprel.ec.europa.eu/) under Regulation (EU) 2023/2534.

Every dryer sold in the EU since July 2025 has to link to three things in its EPREL record:
indicative pre-tax prices of spare parts, repair instructions and spare-part availability.
From 1 January 2027 the energy label also carries a repairability class (A–E).
This project downloads every published dryer record and measures what those links actually point to.

**It describes what manufacturers declared. It does not say that anyone breaks the law.**
The link classification is a URL heuristic and can be wrong; see "Method".

## First snapshot (29 Nov 2026)

- 6,269 dryer models from 278 brands.
- 59 % have a spare-part price link that belongs to that model alone, but 60 % of all price links
  end on a generic page once the redirects are followed (shop root, country selector, service page).
- **Only 11.5 % lead to a page that shows prices**: mostly Candy, Hoover and Haier.
- AEG and Electrolux give a link per model, and all of them redirect to the shop's country selector.
- Bosch, Siemens, Miele and the Whirlpool brands give one service page for every model and every field.
- Beko sends 99.8 % of its 500 models to a contact page; TCL asks for a login.
- 34 % declare a repairability class, and 2,079 of those 2,132 are class A.

- 2.7 % have a confirmed broken link (second check on 3 Dec 2026). Hisense is the worst big brand
  (16.5 %, 404 pages); Daewoo's 55 links time out and count as "not verifiable", not broken.

The link check covers 1,526 distinct URLs. A link only counts as broken after failing twice,
at least 20 hours apart, and a timeout never counts as broken (some big brands, such as
Electrolux and AEG, do not answer automated checks).

## Method

For each link field the value is first classified as `empty`, `placeholder` (`/`, `N/A`…),
`manual`, `other` (text that is not a link), `marketplace` or `url`. URLs then get a depth:

| depth | meaning |
|---|---|
| `homepage` | domain root or language root (`/`, `/es`, `/en-gb/`, `/index.html`) |
| `contact` | contact, customer service or login page |
| `pdf` | a PDF document |
| `page` | any other page |

Per brand: `prices_specific_pct` (price link is a `page` or `pdf`), `own_prices_pct`
(that link is used by no other model of the brand), `same_url_pct`, `generic_prices_pct`
and the declared repairability classes. Brands with fewer than 5 models are listed apart.

Contact details in EPREL records are never stored: only the fields the ranking uses.

## Run it

```sh
python3 -m drw.fetch          # writes data/snapshot.json (about 2 minutes)
python3 -m drw.checklinks     # follows every distinct URL, resumable cache in data/linkcheck.json (slow;
                              # --budget-minutes 40 stops in time and the next run goes on from the cache)
python3 -m drw.history        # one summary per ISO week in data/history/ (re-runs in the same week overwrite it)
python3 -m drw.build          # static site in site/ (ranking, one page per brand, method, data/brands.json and data/brands.csv)
python3 -m unittest           # tests, no network
```

Python 3.10+, standard library only.

## Weekly update

`.github/workflows/weekly.yml` runs on Monday and Tuesday at 06:23 UTC: tests, EPREL download,
link check (at most 40 minutes), weekly summary, site build, commit of `data/` and deploy to Pages.
The Tuesday run re-checks only the links that failed on Monday, so a broken link is confirmed
by two failures at least 20 hours apart. If EPREL does not answer, the site is rebuilt from the
previous snapshot and the run is marked as failed. `pages.yml` redeploys on every push to `main`.

The front page shows a week-by-week table of the totals and the brands whose “Shows prices”
share moved by one point or more since the previous week.

## Licence

Code: MIT. Data: EPREL, © European Union, reused under the Commission's reuse policy.
