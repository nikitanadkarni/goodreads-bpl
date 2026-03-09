# Goodreads → Brooklyn Public Library

See which books on your Goodreads shelf are available at the Brooklyn Public Library — as ebooks or physical copies.

![Python](https://img.shields.io/badge/Python-3.9+-blue) ![Flask](https://img.shields.io/badge/Flask-lightgrey)

## What it does

- Pulls your Goodreads "to-read" shelf via RSS
- Checks **eBook** availability on BPL's OverDrive collection (copies, waitlist, estimated wait time)
- Checks **physical copy** availability by scraping BPL's catalog (location, on-shelf status)
- Shows Goodreads ratings and 2-sentence book summaries
- Filter by availability, sort by wait time
- Track which books you've placed holds on
- Optionally stores your BPL card number in your browser for quick clipboard copy when borrowing

## Quick start

```bash
# 1. Clone the repo
git clone https://github.com/nikitanadkarni/goodreads-bpl.git
cd goodreads-bpl

# 2. Install dependencies (use a virtual environment if you prefer)
pip install -r requirements.txt

# 3. Run it
python app.py
```

Open [http://localhost:5001](http://localhost:5001) in your browser.

## How to use

1. Enter your **Goodreads User ID** (the number in your profile URL: `goodreads.com/user/show/12345678`)
2. Make sure your shelf is [set to public](https://help.goodreads.com/s/article/How-do-I-change-my-Privacy-settings)
3. Hit **Search** and wait ~30-60 seconds while it checks availability
4. Use the filters and sort to find what's available now
5. (Optional) Add your BPL card number under "BPL Card" — it's stored only in your browser and auto-copied to clipboard when you click Borrow/Hold links

## Project structure

```
goodreads-bpl/
├── app.py              # Flask backend — RSS parsing, OverDrive API, BPL catalog scraping
├── templates/
│   └── index.html      # Single-page frontend
├── requirements.txt    # Python dependencies
└── .gitignore
```

## No API keys needed

This app uses:
- **Goodreads RSS** (public, no auth)
- **OverDrive Thunder API** (public endpoint for BPL's collection)
- **BPL legacy catalog** (`iii.brooklynpubliclibrary.org`) for physical copy availability

No API keys, tokens, or library credentials are required on the server side.
