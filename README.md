# Cognitive test battery

Flask/Gunicorn demonstration; not validated or approved for research data.

Render: Python web service, build `pip install -r requirements.txt`, start `gunicorn app:server`. The supplied Gunicorn configuration uses one worker and four threads to preserve the process-local storage lock. Do not scale to multiple workers or instances.

Set `DEMO_MODE=1` for fictitious participants or set `ALLOWED_IDS` to a comma-separated list. Without either, new participants are rejected. Set `DATA_DIR=/var/data` only after mounting a persistent disk there. Without a persistent disk, results may disappear. The blueprint does not provision a disk.

Local: install requirements, set DEMO_MODE=1 or ALLOWED_IDS, run `python app.py`, open http://localhost:10000. Gunicorn is intended for Linux/Render. Optional logo: assets/sdco_logo.png.

Do not upload participant data. The API does not provide production-grade authentication or rate limiting. SQLite stores response and summary rows; Excel exports RESPONSE rows only, as in the original.
