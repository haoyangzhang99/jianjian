# Contributing

Thanks for helping. A few things make reviews quick:

- **Discuss big changes first** in an issue, especially anything touching the Kdenlive project
  format, timing/sync, or the review workflow.
- **Read [docs/DECISIONS.md](docs/DECISIONS.md)** before changing how transcription, cutting,
  translation or rendering works. Several obvious alternatives were tried and failed; the file says
  why.
- **Write mistakes down** in [docs/PITFALLS.md](docs/PITFALLS.md), under their topic, in the same
  pull request as the fix: what went wrong, why, and what to do.
- **jianjian is an installed package** (`pyproject.toml`): `setup.sh` installs it editable into
  `.venv`, so the `jianjian` command runs this folder's code and a pull needs no reinstall, unless
  it adds a dependency (then run `setup.sh` again). No `sys.path` or `PYTHONPATH` tricks: tests find
  the package through `pythonpath` in `pyproject.toml`, the scripts in `tools/` through the install.
  CI runs the unit tests alone, and everything again with ffmpeg on the installed package,
  including an end-to-end edit of a generated video (`tests/test_e2e.py`, no models).
- **Run the unit tests**: install pytest once (`uv pip install --python .venv/bin/python -r requirements-dev.txt`,
  or `.venv/bin/python -m pip install -r requirements-dev.txt`), then
  `.venv/bin/python -m pytest`. They run in seconds and need no models.
- **Test on a real recording** for changes to the pipeline, and include what you checked in the
  pull request: `report.md`'s sync checks, and `tools/verify_words.py` for filler changes.
- **Never commit media or personal data**: no videos, audio, transcripts or `*_edit/` folders.
  Personal notes belong in `STATUS.md`, which git ignores.
- **Keep it local and free**: no paid services or API keys in the default path, and models and
  packages must have open-source licenses (see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)).
- **Match the surrounding code**: plain Python, short functions, comments that explain *why*.

By contributing you agree that your contribution is licensed under the MIT License.
