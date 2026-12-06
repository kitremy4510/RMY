# Rmy for macOS

Rmy's macOS build produces both:

- `dist/Rmy`: a single-file macOS executable.
- `dist/Rmy.app`: a Finder application that registers the `.rmy` document type.
- `dist/Rmy-macOS.app.zip`: a shareable archive that preserves the application bundle.

## Build on a Mac

Open Terminal in the Rmy project folder and run:

```sh
python3 -m venv .venv-macos
source .venv-macos/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements-macos.txt
python build_macos.py
```

The current Mac's architecture is used automatically. An Apple Silicon Mac creates an `arm64` build; an Intel Mac creates an `x86_64` build. A universal build requires a universal2 Python installation and can be requested by adding PyInstaller's `--target-architecture universal2` option to `compile.py`.

The default build is ad-hoc signed, which is suitable for local testing. Public downloads should be signed using an Apple Developer ID and notarized:

```sh
python build_macos.py --codesign-identity "Developer ID Application: Your Name (TEAMID)"
```

Because the application is not notarized automatically, another Mac may require **Control-click → Open** for its first launch.
