# Research Library

A browsable library of health economics and health services research papers collected by Felix's daily research digest.

- `site/` is the static website (no build step). `site/data/library.json` holds the papers.
- `.github/workflows/pages.yml` validates the data and deploys `site/` to GitHub Pages on every push to `main`.
- The daily digest task updates the master library on Felix's computer (`Research News/research_library.xlsx`), exports `library.json` without personal notes, and pushes it here.

## Links

- Browse: `#/` with filters in the URL, e.g. `#/?methods=Difference-in-differences|Instrumental%20variables&countries=Taiwan`
- One paper: `#/p/R0138`
- Papers added on one day: `#/d/2026-12-08`

## Labels

Each paper can carry many labels in six dimensions: research topic, HSR dimension, method, population, country/region and data source. Filters combine with OR inside a dimension and AND across dimensions.
