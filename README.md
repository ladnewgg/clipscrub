# clipscrub

Takes API keys, passwords and other secrets out of the clipboard, and leaves the rest of the text as it was:

    DB_PASSWORD=hunter2!   ->   DB_PASSWORD=[REDACTED:password]

Written in Blood, with a Qt window. Runs on Linux (X11), Windows 10 and 11, and macOS 15 on Apple silicon.

## Use

| | |
|---|---|
| Start **clipscrub** from the applications menu, or `clipscrub-ui` | Show the on-screen window |
| `clipscrub-ui --clean`, `clipscrub-ui --toggle` | Clean the last copy, or switch auto mode |
| `clipscrub filter < file` | Clean a file or a pipe |
| Xfce: click the panel icon, or `clipscrub clean` | Clean what you copied last |
| Xfce: click the word next to it, or `clipscrub toggle` | Switch between `manual` and `auto` |

The window is translucent, stays above the others and can be dragged anywhere; it remembers its place. Auto mode keeps
running when the window is closed. The sliders icon opens the settings: the opacity
of the window, and your own patterns.

On Windows and macOS, closing the window leaves clipscrub in the tray or the menu bar, and that is where auto mode runs:
quitting from there stops it. While auto mode is on, the packaged app starts when you log in.

Each cleaning shows what kinds of secret were removed, and can be undone for 10 seconds.
To clean with a key press on Xfce, bind `clipscrub clean` in Settings > Keyboard > Application Shortcuts.

## Install

**Windows and macOS:** take the app from the latest *build* run on GitHub Actions and unpack it. It is not signed, so the
system warns the first time: on Windows choose *More info > Run anyway*, on macOS allow it in *Settings > Privacy & Security*.

**Linux:**

    ./install.sh --panel     # leave out --panel to skip the button
    ./install.sh --remove

Needs `xclip`, `notify-send`, PySide6 (`python3-pyside6.qtwidgets` and `python3-pyside6.qtnetwork`) and, for the button, `xfce4-genmon-plugin`.

## Your own patterns

Add a regex in the window, or with `clipscrub rules add ticket 'ACME-[0-9]+'`. Every match becomes `[REDACTED:ticket]`,
in both modes. The whole match is removed, also when the regex has groups. `^` and `$` match at each line, `(?i)` at the
start ignores case, and look-behind and back-references are not available: in exchange, no pattern can hang the program.
A new pattern counts from the next copy. They are kept in `~/.config/clipscrub/rules` (`%APPDATA%\clipscrub\rules` on Windows), as plain text, so describe the
shape of a secret there rather than the secret itself. Uninstalling leaves that file.

## The two modes

- **Auto** acts on every copy, so it only removes what it can recognise: tokens with a known prefix, private keys,
  JWTs, `password=...` style pairs, XML, SQL, `curl -u` and similar commands, passwords in URLs, authorization headers, webhooks and card numbers.
- **Click** also removes text that just looks random, such as a password copied on its own.

Auto mode leaves copies made by password managers alone when they are marked as such (KeePassXC does this), because
you made those to paste them. Images, copied files and texts over 8 MB are never touched.

## Limits

- A password copied on its own looks like any other word. Auto mode cannot recognise it, and click mode only does so
  when it mixes upper case, lower case, digits and symbols.
- In auto mode the secret is on the clipboard for a fraction of a second. A clipboard history tool may record it.
- Formatting is lost when a text is cleaned, because the rich copy holds the secret too.
- Wayland is not supported, nor are Intel Macs.

## Privacy

Nothing leaves the computer and no clipboard text is written to disk or to a log. The original is kept in the memory
of the notification process (of the app on Windows and macOS) for as long as Undo is offered.

## Develop

    blood test                                                  # detection rules
    blood build -o build/clipscrub && tests/e2e.sh              # real X server, spare selection

    tests/ui_test.py cli; tests/ui_test.py qt                   # the window: the Linux way, the Windows and macOS way
    pyinstaller packaging/clipscrub.spec                        # the app for Windows or macOS

    samples/make_samples.py --check build/clipscrub             # what survives in 126 made-up secrets

`samples/make_samples.py` alone writes `samples/fake-secrets.txt`, handy for trying things by hand.
The *build* workflow does all of this on the three systems. `ui/desktop.py` holds what differs between them.
`src/detect.blood` holds the rules: add a token prefix to `RULES`, or a name to `KEY_ENDS`.
