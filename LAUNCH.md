# Launch checklist

Target: public repo `dryer-repair-watch` on the project's GitHub account, site on GitHub Pages
(`https://<account>.github.io/dryer-repair-watch/`).

## Before the first push

- [x] First link-check pass complete (1,526 distinct URLs, commit `c68a2ed`).
- [x] Second link-check pass (done 2026-12-03) (>= 20 h after the first, so from 2026-11-30 ~14:00 UTC) so that
      "broken link" counts two failures. Then commit `data/linkcheck.json`.
- [x] `python3 -m drw.history && python3 -m drw.build && python3 -m unittest` green.
- [x] `data/snapshot.json` has no contact fields (`tests/test_normalize.py` checks it).
- [x] Replace the "Facts for posts" numbers below with the ones after the second pass.

## Publish

1. Create the public repo with the API (`POST /user/repos`), push `main`.
2. Pages: source **GitHub Actions** (`POST /repos/{owner}/{repo}/pages` with `build_type: workflow`).
3. First deploy: the push to `main` runs `pages.yml` (build from committed data).
   `weekly.yml` then runs on its Monday/Tuesday schedule.
4. `curl -sI https://<account>.github.io/dryer-repair-watch/` returns 200; `about.html`
   and one brand page open.
5. Open the issues in `ISSUES.md` with the label `good first issue`.

## Repo settings

- Description: "Where tumble-dryer repair links in the EU product database (EPREL) actually lead. Weekly, by brand."
- Topics: `right-to-repair`, `ecodesign`, `eprel`, `open-data`, `tumble-dryer`, `eu`.
- Website: the Pages URL.

## Facts for posts (first pass 2026-11-29, second pass 2026-12-03)

- 6,269 tumble dryers from 278 brands registered in EPREL under Regulation (EU) 2023/2534.
- 59.4 % have a spare-part price link that belongs to that model alone, but 60.1 % of all price
  links end on a generic page (shop root, country selector, service page).
- Only 11.5 % lead to a page that shows prices: Candy (288 models), Hoover (230) and Haier (176),
  all on the same `prices-*.he.services` sites.
- AEG's 598 per-model links all redirect to `aeg.com/shop/`, a country selector with no prices.
  Electrolux's 543 do the same with `electrolux.com/shop/`.
- Bosch (416), Siemens (219), Miele (161) and the Whirlpool brands give one service page, the same
  for every model and for all three fields; no prices on it.
- Beko (500 models) points 99.8 % of them to a contact page. TCL asks for a login.
- LG gives a PDF for 287 models in which no prices can be read automatically.
- 2.7 % have a confirmed broken link (two failures 20 h+ apart; timeouts excluded). Hisense:
  16.5 % (404). Gorenje: 6.2 %.
- 34 % declare a repairability class, and 2,079 of those 2,132 are class A. The class goes on the
  energy label from 1 January 2027.

Wording rule: say "declared in EPREL", with date and source. Never "breaks the law".
