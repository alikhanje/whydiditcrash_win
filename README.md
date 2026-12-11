# WhyDidItCrash

Windows tool that finds out why your PC crashed. It reads the Windows
Event Log, detects blue screens (BSOD) and unexpected shutdowns, and
explains the stop code in plain language.

## Features

- Reads crash events (ID 41, 1001 and 6008) from the Windows System event log
- Parses the bugcheck stop code and its parameters
- Groups related events into incidents (BSOD, power button hold,
  or shutdown without a blue screen)
- Explains known stop codes: what happened, likely causes, what to check
- Reads minidumps without a debugger: exact crash time, failed module, third-party
  drivers on the stack (asks for administrator rights)
- Records temperature, memory and load in the background (off by default) and shows
  the last minutes before a crash
- Shows everything on a local web dashboard: crash timeline, explanations, sensor charts
- Finds repeating crashes: same stop code, same place in the code
- Keeps a local crash history, so old crashes stay visible after Windows clears the log

## Requirements

- Windows 10/11
- Python 3.12+

## Quick start

    python -m venv .venv
    .venv\Scripts\activate
    pip install -r requirements.txt
    python gui.py

The dashboard opens in your browser. It works offline and is available only on this
computer (`127.0.0.1`). The program stops by itself after you close the page.

`python main.py` checks the log without a window and shows a message only when
there are new crashes.

Background recording is turned on with a switch on the page and starts with Windows. It takes
a sample every 5 seconds and keeps 7 days in `%LOCALAPPDATA%\WhyDidItCrash\metrics.db`.

The history is stored in `%LOCALAPPDATA%\WhyDidItCrash\history.db` (SQLite, no
server needed). Delete the file to clear it.

## Tests

    python -m pytest

## Build

    pyinstaller --onefile --windowed --name WhyDidItCrash --add-data "web;web" gui.py

## Project structure

    backend/    event reader, parser, incident grouping, stop code reference,
                repeat detection, minidump parser, sensor recorder,
                crash history (SQLite), local web server
    web/        dashboard page (HTML, CSS, JavaScript, no dependencies)
    tests/      pytest tests
    gui.py      starts the dashboard
    main.py     background check, shows a message about new crashes

## Download

Get the latest `WhyDidItCrash.exe` from the [Releases](../../releases) page
and run it. No installation or Python required.


## How to use

1. Run `WhyDidItCrash.exe`
2. The dashboard opens in your browser and checks the log. Choose a period if needed
3. Select a crash on the timeline or in the list to see the explanation
4. Press **Разобрать минидампы** to add details from minidumps (Windows will ask
   for administrator rights)




## Roadmap

- [ ] AI explanations for stop codes missing from the reference
- [x] System metrics (CPU, RAM) before a crash
- [x] Web dashboard