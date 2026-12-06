# RMY

<img src="assets/rmy-logo.png" alt="RMY logo" width="160">

A small interpreted programming language with a built-in desktop editor and runner, implemented in Python. Write `.rmy` programs, create windows and drawings, and compile programs into standalone applications.

Made for fun by Kit Remy. Open source under the [MIT license](LICENSE).

## Get started

Python 3.12 with Tkinter is recommended for the Windows source setup, including image and audio dependencies. The normal Windows Python installer includes Tkinter. The file association launcher is Windows-only.

Download this repository using **Code > Download ZIP** and extract it, or clone it with Git. Open a terminal in the extracted project folder and run:

```powershell
python -m pip install -r requirements.txt
python rmy.pyw
```

The second command opens the desktop editor. Use **Open** to choose a program and **Run** to run it. To run the included hello-world example directly:

```powershell
python rmy.pyw examples/hello.rmy
```

Image features use Pillow; sound features use pygame. Both are included in `requirements.txt`.

## A little RMY

Save this as `hello.rmy`, then open it in the editor or run `python rmy.pyw hello.rmy`:

```rmy
{
 return "Hello, world!";
 return 0;
}
```

Explore the [examples](examples/) and the [language reference](docs/LANGUAGE.md) for syntax, graphics, input, RS pages, and more.

## Compile a program

Install the build tools, then compile an RMY program:

```powershell
python -m pip install -r requirements-dev.txt
python compile.py examples/hello.rmy
```

The executable is written to `examples/dist/`. Builds target the operating system on which PyInstaller runs. The compiler also accepts `.py` and `.pyw` scripts.

## Open RMY files by double-clicking on Windows

Build the file launcher:

```powershell
python -m pip install -r requirements-dev.txt
python compile.py rmy_file_launcher.py --name RmyFileLauncher
```

Then register it for your Windows user account:

```powershell
dist\RmyFileLauncher.exe --register
```

This changes your per-user `.rmy` file association. Keep the executable in place after registering it. Running the launcher without arguments opens a file picker.

## Repository contents

| File or folder | Purpose |
| --- | --- |
| `rmy.pyw` | Interpreter, editor, and runner |
| `compile.py` | Standalone application build helper |
| `rmy_file_launcher.py` | Windows launcher and file association helper |
| `assets/` | Application logos and icons |
| `examples/` | Sample RMY programs |
| `test_rmy.py` | Existing interpreter regression tests |
| `docs/LANGUAGE.md` | Detailed language documentation |
| `docs/author-notes.md` | Original project notes |
| `build_macos.py`, `macos/` | Existing macOS build helper and notes |

## Development

Install the dependencies and run the existing tests:

```powershell
python -m pip install -r requirements-dev.txt
python -m unittest test_rmy -q
```

GitHub Actions also runs the tests on Windows. Bug reports and pull requests are welcome; include a small RMY example and the behavior you expected.

## License

Copyright (c) 2026 Kit Remy. See [LICENSE](LICENSE) for the MIT license terms.
