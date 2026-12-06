# Rmy 0.22

Rmy is a small interpreted programming language implemented in Python. Rmy source files use `.rmy`; RS page programs use `.rs`. A program may use `%code ... %end` or one outer `{ ... }` block.

The official borderless Rmy logo is stored in `assets/rmy-logo.png`. Rmy editor windows, program windows, compiled Rmy executables, and the Windows `.rmy` file association use the generated icon assets in that folder.

## Run it

### Sounds and imported images

RS pages use `Create-Element page 10;`. Add an optional settings block, for
example `Create-Element page 10 { -title="Ducks"; -size (640 480); };`.
Drawings target that ID. `page.jump(next);` navigates by page creation order.
Window and overlay creation commands accept the same optional settings block.

```rmy
{
 %use ("duck.png")
 quack=Create-Element sound "quack.wav";
 Create-Element window 2;
 Create-Element image (20 30) "duck.png" 2;
 sound.play(quack);
}
```

Media paths are relative to the Rmy file. Import images with `%use ("path")`
before creating image elements. Images use their original size and retain
transparency; their position can reference variables. Sound playback is
asynchronous. Running from Python requires Pillow for images and pygame for
audio (`pip install Pillow pygame`); WAV and OGG are recommended audio formats.
Images and sounds remain separate files alongside the program.

List indexes may be overwritten, for example `$a[y]=math.add($a[y],1);`.
The built-in editor connects next-line opening braces to their matching closing
braces with a guide line.

Requires Python 3 with Tkinter (included with normal Windows Python installs).

```powershell
python rmy.pyw examples/hello.rmy
python rmy.pyw examples/window_demo.rmy
python rmy.pyw
```

The last command opens the desktop editor/runner.

## Rmy 0.22 highlights

- Conditional blocks can use `(condition) ? { true commands; }; : { false commands; };`; the false branch is optional.
- Ordinary `if (condition)` statements may place `{` on the following line. This does not change the `? :` form.
- A complete program may start with `{` and end with `}` instead of using `%code` and `%end`.
- Signed numbers use `negative(value)` and `positive(value)`: `negative(3)` is `-3`, and `positive(negative(3))` is `3`. `math.abs(value)` returns absolute value.
- The built-in editor's **Colors** button customizes and saves every syntax color and the background.
- Operator defaults are `:` green, `&` blue, `%` lavender, `%%` purple, `##` orange, grouped `!()` red, and XOR `^` dark pink.

- `//` creates a comment through the end of the line; `~~ ... ~~` remains the closed block-comment form.
- Named function parameters are local: `function quack($0) { ... }`. Use `<$0>` inside that function to access the global `$0`.
- Compact declarations use `define public int ($duck) 5;`. Lists use `define public list ($quack) \string([0:"quack",quack:"Quack!",&other:"others"]);`.
- `try`, `except`, `yes`, and `finally` provide structured error flow. A list fallback can be caught as `"&other.type"`.
- `output.text([color,style,text],...)` uses four style bits in Strikethrough, Underline, Bold, Italic order.
- Elements accept `rel|1:2`, `rel|any:2`, and `abs|76` references.
- Simplified drawing includes `Create-Element text "000000" (0 0) "Ducks" 2;` and `Create-Element Box (0 0) (20 20) 2 -fill "FF0000" -click ducks();`.
- RS `.rs` programs use `page { ... };` and `page.jump(...)`. The desktop code app now supports multiple tabs and both `.rmy` and `.rs` files.

## Math

Math operations produce values and can be used in assignments or variable definitions.

```rmy
^answer^ = math.add 10 5;
^difference^ = math.sub 10 5;
^product^ = math.multiply 10 5;
^quotient^ = math.div 10 5;
^power^ = math.POW 2 8;
^root^ = math.sqrt 81;
^distance^ = math.abs(negative(12.5));
```

## Compile to an EXE

The helper compiles both `.rmy` programs and ordinary `.py` scripts. It uses PyInstaller and disables the console by default.

### macOS one-file executable and `.app`

On a Mac, run `python build_macos.py`. This creates a single executable at `dist/Rmy`, a Finder application at `dist/Rmy.app`, and a shareable `dist/Rmy-macOS.app.zip`. The app registers `.rmy` as an Rmy source document type. See `macos/README.md` for setup, architecture, signing, and notarization notes. PyInstaller builds are platform-specific, so this Mac build must be produced on macOS rather than Windows.

```powershell
python -m pip install pyinstaller
python compile.py examples/window_demo.rmy
python compile.py another_program.py
python compile.py windowed_program.pyw
```

Executables are written to the source file's `dist` folder. Compiled Rmy programs show their returned text and `[Rmy Exited With Code 0]` in a dialog. Use `--console` only when a Python script actually needs a console.

Ordinary `.py` and `.pyw` programs receive the transparent purple Python icon by default. Rmy programs retain the blue Rmy icon. Pass `--icon another.ico` to override either default.

## Double-clicking `.rmy` files on Windows

`rmy_file_launcher.py` is the source for the console-free file launcher. Build it and register the resulting executable with:

```powershell
python compile.py rmy_file_launcher.py --name RmyFileLauncher
dist\RmyFileLauncher.exe --register
```

The per-user association opens a double-clicked `.rmy` file with `dist\RmyFileLauncher.exe`. Running the launcher without a path opens a file picker. Registration does not require changing the machine-wide file association.

## Language syntax

Most statements end in `;`.

## Comments

Comments begin with `~~` and must end with another `~~`. They may be inline or span multiple lines.

```rmy
return "before";

~~ This entire section is ignored.
It can contain multiple lines and Rmy-looking code.
return "not executed";
~~

return "after"; ~~ an inline comment ~~ return 0;
```

Comment markers inside quoted text are treated as ordinary text.

```rmy
%code
define (^count^) {
 -val=0;
}

define [sayHello] {
 return "hello";
 bk;
}

again:
return "count is ^count^";
^count^ = 1;
if (^count^ -eq 1) {
 jump sayHello;
};
return 0;
%end
```

- `return "text";` prints text. `return 0;` through `return 255;` ends the program with that exit code.
- `return.close;` closes every Rmy window and exits the program with code 0. It is useful in button and click functions.
- `jump name;` and `jmp name;` call a `:name:` label or a function. `bk;` returns to the caller.
- `wait 500;` pauses for milliseconds.
- Labels use assembly syntax on their own line: `ducks:`. Jump to them with `jump ducks;` or `jmp ducks;`, and use `bk;` to return.
- Variables are declared with `define (^name^) { -val=...; }`, read as `^name^`, and changed with `^name^ = value;`.
- Functions are declared with `define [name] { ... }`.
- `if (condition) { ... };` and `while (condition) { ... };` accept PowerShell-style comparison operators: `-eq`, `-ne`, `-gt`, `-ge`, `-lt`, `-le`, `-and`, `-or`, and `-not`. Symbolic order aliases are `>` (`-gt`), `<` (`-lt`), `>=` or `=>` (`-ge`), and `<=` or `=<` (`-le`).
- Window button actions can name a function or contain a statement. Text and titles are refreshed automatically when referenced variables change.

## Windows and drawing

Window code is written as dash commands inside a multiline `{ ... }` block. The equals sign remains optional for compatibility.

```rmy
define (^mouseX^) { -val=0; }
define (^mouseY^) { -val=0; }
define (^color^) { -val="4F8CFF"; }

define [turnRed] {
 ^color^ = "FF0000";
 bk;
}

window {
 -title "Drawing";
 -windowlocation ^mouseX^ ^mouseY^;

 -shape (20 20) (220 20) (220 140) (20 140);
 -fill ^color^;
 -click [turnRed];

 -text 000000 40 55 "Click me" 22;
 -click [turnRed];
 -text 333333 40 90 "Mouse: ^mouseX^, ^mouseY^" 13;

 -windowclose true;
 -windowminimize true;
 -windowmaximize false;
 -windowend;
};
```

- `-shape` creates a filled polygon from three or more `(x y)` points.
- `-fill` sets the preceding shape's fill color. Six-digit colors may omit `#`.
- `-text color x y "content" size` draws text on the window canvas.
- `-click [command]` attaches a function or Rmy command to the preceding shape or text.
- `-windowlocation ^x^ ^y^` continuously stores the canvas-relative mouse position. It is disabled when omitted.
- Coordinates, colors, and text are redrawn from their variables automatically.

## Keyboard input

The built-in global keyboard value contains the most recently pressed key while an Rmy window is active. It does not need to be declared. Its preferred spelling is `$0`:

```rmy
window {
 -title "Keyboard Input";
 -text 000000 20 20 "Last key: $0" 18;
 -windowend;
};
```

The aliases `$0`, `$key.key`, `$k.key`, `^0^`, `^k^.key`, `^^k^.key^`, `^k.key^`, `^key^.key`, and `^^key^.key^` all refer to the same value. Named keys use Tk names such as `space`, `Return`, `Escape`, `Left`, and `F1`. The value remains set until another key is pressed or the program ends.

Use `-key [function]` to execute a function whenever the window receives a keypress. `$0` is updated before the function runs:

```rmy
define [handleKey] {
 if ($0 -eq "Left") {
  ^x^ = math.sub ^x^ 10;
  ^x2^ = math.sub ^x2^ 10;
 };
 bk;
}

window {
 -title "Keyboard Movement";
 -key [handleKey];
 -shape (^x^ 40) (^x2^ 40) (^x2^ 90) (^x^ 90);
 -fill 4F8CFF;
 -windowend;
};
```

The key function may contain multiple lines. The window redraws after it finishes, so changed shape coordinates appear immediately.

Other supported fields are `id`, `title`, `textbox`, `txtaction`, repeated `button`/`action` pairs, `draggable`, `windowclose`, `windowminimize`, and `windowmaximize`.

## Battery and standard environment

`$7` is an always-available, live battery global. Reading it refreshes the system battery status:

```rmy
return "$7";             ~~ battery percentage ~~
return "$7[-val]";       ~~ battery percentage ~~
return "$7[-charging]";  ~~ 0 when unplugged, 1 when charging ~~
```

A battery level of `-1` means the operating system did not report a battery.

Use the initialization directive before `%code` to create `$env.std`:

```rmy
#! init env.std | battery charging brightness
%code
return "$env.std[-batterylevel]";
return "$env.std[-charging]";
return "$env.std[-brightness]";
%end
```

Available selectors are `any`, `battery`, `charging`, `wifi_net`, `wifi_connected`, `brightness`, and `computername`. Omitting the selector is the same as `any`.

The fields stored in `$env.std` are `batterylevel`, `charging`, `wifinet`, `wificonnected`, `brightness`, and `computername`. Wi-Fi fields are empty/`0` when disconnected, and an unavailable brightness is `-1`.

Reading `wifinet`, `computername`, or `$env.std` as a whole displays:

```text
Warning: This file may be harmful to your computer
```

The warning is lazy: `any` does not show it if the program never reads either sensitive field. Normally each sensitive read warns. Add `--suppress_warning` to reduce that to one warning per execution:

```rmy
#! init env.std | wifi_net computername --suppress_warning
```

Window flags accept the built-in boolean constants `$true` and `$false`. These constants are values, not user-defined variables:

```rmy
-textbox $false;
-windowclose $true;
-windowmaximize $false;
```

## Exit-code display control

Add an exit-display flag to `return`, `return.close`, inside a window, or on a window declaration. `return.close` closes every Rmy window and quits using the supplied code.

```rmy
return.close 0 -DontReturnExitCode;

window -DREC {
 -title "Quiet window";
 -windowend;
};
```

Aliases are `-DontReturnExitCode`, `-DREC`, `-dEC`, `-dECoEXE`, `-de`, `-dc`, and `-d`. The `-dECoEXE` form applies only to compiled executables; the others apply in both the editor and EXEs.

## Window geometry and squits

`-size (width height)` controls window size. `-pos (x y)` chooses a screen position and is clamped to the visible screen. One squit equals 10 ordinary window points.

```rmy
window {
 -title "Squit tester";
 -size (64 40);
 -pos (2 2);
 -Squit;
 -ShowSquit;
 -windowend;
};
```

`-Squit`, `-q`, and `-s` enable squit units. `-ShowSquit`, `-ss`, `-sq`, `-QShowSquit`, `-Qss`, and `-Qsq` display the hovered squit cell and its coordinates. In squit mode, `-windowlocation` also reports squit coordinates.

## Overlays

An overlay is borderless, always on top, and supports normal Rmy drawing and input commands.

```rmy
overlay {
 -size (300 80);
 -pos (20 20);
 -opacity 0;
 -show ($0 -eq "space") (1500) ($false);
 -text 000000 10 10 "Space was pressed" 18;
 -windowend;
};
```

Opacity ranges from `-32768` (transparent) through `0` (half transparent) to `32767` (fully visible). `-show` receives a show condition, duration in milliseconds, and hide condition. Use duration `0` when the third condition controls hiding.

## Window IDs and destruction

Every window and overlay has an ID. Set one with `-id`; omitted IDs are assigned automatically starting at `0`. The two destroy spellings intentionally work on either window type.

```rmy
overlay {
 -id=notice;
 -text FFFFFF 10 10 "Closing soon" 18;
 -windowend;
};

wait 1000;
window.destroy(notice); ~~ overlay.destroy(notice) also works ~~
```

`self.destroy();`, `process.destroy(self);`, and `process.destroy(rmy);` close all Rmy windows and stop the current Rmy execution with code `0`.

## Processes and screen capture

Rmy tracks processes by IDs chosen by the program:

```rmy
process.create(<notepad.exe>,<notes>);
wait 1000;
process.capture(notes); ~~ creates an overlay snapshot with ID notes ~~
process.destroy(<notepad.exe>,<notes>);
```

For safety, `process.destroy(process,id)` only terminates a process created and tracked by the same Rmy execution. `process.capture(id)` is currently supported on Windows and requires that process to have a visible window.

`render` creates a live screen texture in an existing Rmy window or overlay. The first four points select an area relative to the chosen display; the second four points define the destination area, and the final ID chooses the destination window.

```rmy
overlay {
 -id=20;
 -size (400 250);
 -pos (20 20);
 -windowend;
};

render(
 display.capture (0 0) (400 0) (400 250) (0 250) 1,
 (0 0) (400 0) (400 250) (0 250) 20
);
```

On ordinary Windows, display IDs start at `1`, with the built-in/primary display first. On RemyOS and HoneyOS they start at `0`. Run `pixelfind.pyw` to show global cursor coordinates and the current display number without opening a console; press any key to close it.

## Modules

```rmy
%use <duck>
%use <filesystem.s>
%use (C:\projects\rmy\custom.m)
```

- `%use <name>` loads `name.m` from `~/rmy/rmybuild/modules` on Windows.
- `%use <name.s>` loads from the `system` subfolder.
- `%use (path)` loads an explicit path on any OS.
- Circular imports produce an error.

Named and system module modes error on non-Windows systems. `$1` reports the OS: `0` Windows, `1` macOS, `2` Linux, `3` Android, `4` Linux Mint, `5` RemyOS, `6` HoneyOS, or `7` another OS. `$1.v`, `$1-v`, and `$1 -v` report the platform version.

## Updated expressions and typed variables

```rmy
define int ($score) {
 -data=7;
}

define string ($literal) {
 -data='$score';
}

^answer^ = math.add(6,2);
^remainder^ = 7 % 3;
return "$score.int";
```

Supported declared types are `int`, `float`, `string`, `bigint`, and `bigdecimal`. Single-quoted text is literal; double-quoted text expands variables and command substitutions. The old space-separated math form remains compatible.

Variables with multiple dash fields support three equivalent index forms: `$name[-field]`, `$name[field]`, and `$name["field"]`. The dash belongs to the declaration syntax and is optional when reading an indexed field.

`join(arg1,arg2,...)` accepts any number of arguments and concatenates their evaluated values without inserting a separator. `join()` returns an empty string.

`get-time` returns the current Unix timestamp as a signed 64-bit integer in whole seconds. It can be used anywhere a value is accepted: `$started = get-time;`.

## Dynamic commands, binary values, and expanded conditions

`run value;` evaluates the value and executes it as Rmy source. `bin` declares a fixed-width binary string and `setbin` changes a one-based bit:

```rmy
define public string ($command) { -data='return "dynamic"'; }
define public bin 6 ($bits) { -val=000000; }
run $command;
setbin $bits 3 1; ~~ $bits is now 001000 ~~
```

Conditions support `-like`, `-has`, and `-contains` for ordered substring checks; `-f` for any matching character; `-fs` for every required character in any order; `-xor`; and unary `!`. Symbolic forms are `#`, `%`, `%%`, `^`, `!`, `:` (is/equality), `|` (is a multiple of), `&`, and `*`. `!(condition)` negates an entire grouped condition, including compact `&` chains. `else` and `elseif` may follow an `if` block.

Variable declarations can select the first matching repeated `-data`/`-val` entry:

```rmy
define public string ($ducks) {
  -data="nothing"@($case:0)
  -data="$case"@(!$case:0)
}
```

## Asynchronous waits and servers

`wait -w 10 { ... };` schedules its block after ten seconds without pausing the current execution. Add `-f` before the block to force the callback even while another task is running. `wait -all milliseconds;` blocks all normal Rmy execution tasks. `Start-Server 192.168.1.158;` starts a small HTTP server on port 8080; append `:port` to choose another port. `self.destroy()` and `return.close` stop owned servers and pending timers.

`Create-Server ($server);` reads a bind address from the variable, starts the server, and changes the variable to its reachable URL. `Read-Server ($server);` performs an HTTP GET, prints the response, and stores it in `$server[-data]`; the URL remains available as `$server[-address]`.

## Command-based window elements

The original `window { ... }` syntax remains compatible. Elements can now also be created outside the window block:

```rmy
Create-Element window 2;
Create-Element shape (0 0) (0 10) (10 10) (10 0) 2;
Modify-Element 1:2 "000000%60" shapeClicked();
Disable-Element (1:2);
Activate-Element (1:2);
```

Each window starts with local element `0`; later elements use `1`, `2`, and so on. Every element also receives a process-wide unsigned 64-bit absolute object ID. Colors may use `RRGGBB%opacity`. `Modify-Element id "color" function()` recolors a shape or text element and adds or replaces its click action. Use `none` to remove the action. The older parenthesized and `[function]` forms remain compatible during migration.

`Text-Box (inputColor) (x) (y) (defaultText) (defaultColor) (size) (outline) (variable);` adds editable text. A following `Text-Customize (block) (allow) (blockedStrings) (blockedReplacement) (replaceAny);` configures filtering. Use `String-Nothing` for no list and `Text-Any` for unrestricted characters. The current text is stored in the variable; its `active` and `ya` fields hold filtering metadata.

## Settings

`Get-Setting(setting)` reads `Brightness`, `Resolution`, `Apps_Open`, `Focus_App`, `Language`, `Time format`, accessibility values, `Graphics`, `Storage`, or `Ram`. `Change-Setting` accepts brightness, time format, and accessibility settings. Accessibility changes display the required dark security overlay with **Yes**, **No**, **More**, and **Trust this app** controls.

## Editor additions

The built-in editor now has saving (`Ctrl+S`), line numbers, absolute object IDs, clickable local object IDs, complete highlighting for the new commands, and multiple cursors. Ctrl+click adds a cursor; a normal click removes all extra cursors. The first four carets are red, blue, yellow, and green respectively.

```rmy
^message^ = join("Duck ", "says ", $sound, " #", 3);
```

Parameterized functions accept positional arguments named `!0`, `!1`, and onward. All three declaration forms are supported:

```rmy
define first(!0,!1) {
 return "!0 !1";
 bk;
}

define function second(!0) {
 return !0;
 bk;
}

function third(!0) {
 return !0;
 bk;
}

jump first("hello","world");
second("direct call");
```

Command substitution uses `@(command)!%`:

```rmy
define string ($computer) {
 -data="@(hostname)!%";
}
```

`$2` contains the latest key and repeat count as `key:amount`. The first press is amount `0`; repeats increment it, and a different key resets it. Five consecutive Escape presses close the program. The alternate emergency sequence is Ctrl+Alt+`|`, Ctrl+Alt+`\`, Delete, then Backspace.

## Window update cycle and mouse input

An `UPDATE { ... };` block runs immediately after each window refresh. `$3` is `1` while the left mouse button is held, and `$6` is `1` while the right mouse button is held. `$4` and `$5` contain the cursor's canvas X and Y coordinates. In squit mode, those coordinates are measured in squits.

```rmy
UPDATE {
 if ($3 -eq 1) {
  $x = $4;
  $y = $5;
 };
};

window {
 -title="Mouse tracker";
 -draggable;
 -text FFFFFF $x $y "Dragging" 16;
 -windowend;
};
```

`-draggable` lets the window be moved by dragging its canvas. It is especially useful for overlays.

## Public and private variables

Visibility is written between `define` and the datatype. Existing declarations without a visibility keyword remain public.

```rmy
define public int ($score) { -data=0; }
define private int ($secret) { -data=7; }
define public int ($empty). ~~ shorthand initialized to 0 ~~
```

Public values work everywhere. Private values can be read directly, printed, returned from functions, or passed through `join(...)`. If an assignment tries to transform a private value with math, modulo, interpolation, or another operation, that private input becomes `0` for that assignment. The stored private value is not erased.

Add `?` immediately after a variable's closing parenthesis to allow a null value:

```rmy
define public float ($ducks)? {
 -val=null;
}
```

The nullable marker remains attached to the variable, so later assignments such as `$ducks = null;` are also allowed. Assigning `null` to a declaration without `?` stops execution with `NullError: A variable cannot have a null value`.
