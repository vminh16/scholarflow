# Landing page

Static HTML/CSS/JS, no build step. Published by `.github/workflows/pages.yml` to
https://vminh16.github.io/scholarflow/ whenever `site/` changes on `main`.

- Download buttons and the download counter read the GitHub Releases API in the browser.
  GitHub counts every installer download, so the page needs no server.
  Rate limit: 60 requests/hour per visitor IP; past that, the buttons fall back to the Releases page.
- Preview locally: `python3 -m http.server -d site 8000`.

## TODO
- **Web app** card is a placeholder ("Coming soon"): it needs a hosted backend with a GPU.
  When one exists, replace the disabled button in the `web.t` card of `index.html` with its link.
- **Browser extension** card is a placeholder too.
