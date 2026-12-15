# Repository Guidelines

## Project Structure & Module Organization

StyleDNA is a Russian-language Streamlit application. Keep session state, forms, and navigation in `app.py`. Use `src/analysis.py` for image processing and model inference, `src/stylist.py` for ranking and preference handling, and `src/art.py` and `src/report.py` for collages and PDF output.

The two wardrobes share `data/catalog.json`. Verify each product's marketplace, SKU, URL, photo, rating, and count against its source. Ozon counts reviews and Wildberries counts ratings. Keep the 4.8 and 500 minimums, use supported shapes and colors, and update `compiled` after refreshing the catalog. Place demo images, fonts, licenses, and styles under `assets/`. Never commit user photos, generated reports, or model weights.

## Development Commands

Use Python 3.11. Run these commands from the root with the virtual environment activated.

- `python -m pip install -r requirements-dev.txt` installs the app and test tools.
- `python -m streamlit run app.py` serves the UI locally.
- `python -m pytest -v` runs the full suite, including both pinned Hugging Face models.
- `python -m pytest -m "not integration"` runs without model downloads.
- `ruff check src tests app.py` checks code quality. Use `ruff format src tests app.py` for formatting.

## Coding Style & Testing

Use four spaces, snake_case functions, PascalCase classes, and uppercase constants. Keep user-facing text in Russian. Cache shared model weights, catalog vectors, and product thumbnails. Keep personal inputs in session state.

Place pytest cases in `tests/test_*.py` and name functions `test_<behavior>`. Mark real inference tests with `@pytest.mark.integration`. Cover both wardrobes, malformed input, exclusions, and targeted edits. No coverage percentage is enforced.

## Commits & Deployment

Write imperative commit subjects such as `Handle Russian clothing exclusions`. Include the change, related issue, checks run, and screenshots for UI changes in pull requests.

GitHub Actions tests each push. Only a passing current `main` revision may advance `deploy`. Connect Streamlit Community Cloud to `deploy` and keep that branch managed by the workflow.
