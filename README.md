# clipscrub

clipscrub takes API keys, passwords and other secrets out of your clipboard, so you can paste a log or a config file into a chat, a ticket or an AI prompt. The rest of the text stays as it was.

    DB_PASSWORD=hunter2!   ->   DB_PASSWORD=[REDACTED:password]

![The clipscrub window after removing a password, and its settings](docs/window.png)

It is written in [Blood](https://blood-lang.org), with a Qt window. Everything runs on your computer: clipscrub makes no network connections.

## What it removes

- API keys and tokens with a known prefix, from more than 40 services, including OpenAI, Anthropic, GitHub, GitLab, Stripe, Slack and Google
- private keys, JWTs, authorization headers and webhook URLs
- passwords in `password=...` pairs, XML, SQL, URLs and commands such as `curl -u`
- card numbers
- anything that matches [your own patterns](#your-own-patterns)

There are two ways to use it:

- **Clean clipboard** cleans what you copied last. It also removes text that only looks random, such as a password copied on its own.
- **Clean every copy** (auto mode) checks each copy as you make it. It only removes what it can recognize, so it won't touch a random-looking string.

After each cleaning you see which kinds of secrets were removed, and you have 10 seconds to undo it.

## Install

### Windows and macOS

You need Windows 10 or 11, or macOS 15 on Apple silicon.

1. Sign in to GitHub, open the latest run of the [build workflow](https://github.com/ladnewgg/clipscrub/actions/workflows/build.yml) and download `clipscrub-windows` or `clipscrub-macos`.
2. Unpack it, then start `clipscrub-window.exe` or `clipscrub.app`.

The apps are not signed, so the system warns you the first time. On Windows, choose *More info > Run anyway*. On macOS, allow the app in *System Settings > Privacy & Security*.

These two versions are new. The Windows app passes its tests on GitHub's machines but is not yet in daily use. **The macOS app is not ready yet.** Its first test on a Mac found a bug in auto mode. The fix still has to be confirmed on a Mac, and GitHub rarely has one available; until then, `clipscrub-macos` is missing from the downloads.

### Linux

clipscrub needs X11. It is developed on Debian 13 with Xfce.

1. Install [Blood](https://blood-lang.org) 0.0.25 and Clang 16 or newer.
2. Install the packages it uses:

       sudo apt install xclip libnotify-bin python3-pyside6.qtwidgets python3-pyside6.qtnetwork

3. Build and install it for your user:

       git clone https://github.com/ladnewgg/clipscrub.git
       cd clipscrub
       ./install.sh

On Xfce, `./install.sh --panel` also adds a panel button (it needs `xfce4-genmon-plugin` and restarts the panel). `./install.sh --remove` uninstalls clipscrub and keeps your patterns.

## Use

Start **clipscrub** from the applications menu. The window stays above the others. Drag it by any empty spot; it remembers where you left it. The sliders icon opens the settings, with the window's opacity and your patterns.

![The clipscrub window, see-through over a wallpaper, with auto mode on](docs/window-transparent.png)

Auto mode keeps running when you close the window. On Windows and macOS it runs in the tray or menu bar app, so quitting from there stops it. While auto mode is on, clipscrub starts when you log in.

From a terminal:

| Command | What it does |
|---|---|
| `clipscrub filter < file` | Cleans a file or a pipe (all systems) |
| `clipscrub rules` | Lists your patterns (all systems) |
| `clipscrub clean` | Cleans the clipboard (Linux) |
| `clipscrub toggle` | Switches auto mode (Linux) |

On Linux, you can bind `clipscrub clean` to a keyboard shortcut.

## Your own patterns

Add a name and a regex in the settings, or run:

    clipscrub rules add ticket 'ACME-[0-9]+'

Every match becomes `[REDACTED:ticket]`, starting with the next copy. The whole match is removed, even when the regex has groups. `^` and `$` match at each line, and `(?i)` at the start ignores case. Look-behind and back-references are not available, which is why no pattern can hang the program.

Patterns are saved as plain text in `~/.config/clipscrub/rules`, or `%APPDATA%\clipscrub\rules` on Windows. Describe the shape of a secret there, never the secret itself.

## Limits

clipscrub lowers the risk of pasting a secret by accident. It can miss some, so check what you paste when it matters.

- A password copied on its own looks like any other word. Auto mode can't recognize it. **Clean clipboard** can, but only if it mixes uppercase, lowercase, digits and symbols.
- In auto mode, the secret is on the clipboard for a fraction of a second. A clipboard history tool may record it.
- Cleaning a text removes its formatting, because the formatted copy holds the secret too.
- Images, copied files and texts over 8 MB are left alone. So are copies that a password manager marks as its own, as KeePassXC does.
- Wayland and Intel Macs are not supported.

## Privacy

Clipboard text is never written to disk or to a log. The original stays in memory only while you can undo.

## Development

    blood test                                        # detection rules
    blood build -o build/clipscrub                    # the program
    samples/make_samples.py --check build/clipscrub   # 126 made-up secrets
    tests/e2e.sh                                      # the Linux clipboard, on a real X server
    tests/ui_test.py cli                              # the window on Linux
    tests/ui_test.py qt                               # the window as on Windows and macOS
    pyinstaller packaging/clipscrub.spec              # the Windows or macOS app

`tests/e2e.sh` and `tests/ui_test.py cli` share an X selection, so run them one after the other. GitHub Actions runs the tests on all three systems at every push.

- `src/detect.blood` has the detection rules. To add a token prefix, edit `RULES`; to add a key name, edit `KEY_ENDS`.
- `ui/clipscrub_ui.py` is the window.
- `ui/desktop.py` has what differs between systems.

## License

[MIT](LICENSE)
