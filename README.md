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

`python main.py` checks the log without a window and shows a message only when
there are new crashes.

Background recording is turned on with a checkbox and starts with Windows. It takes
a sample every 5 seconds and keeps 7 days in `%LOCALAPPDATA%\WhyDidItCrash\metrics.db`.

The history is stored in `%LOCALAPPDATA%\WhyDidItCrash\history.db` (SQLite, no
server needed). Delete the file to clear it.

## Tests

    python -m pytest

## Project structure

    backend/    event reader, parser, incident grouping, stop code reference,
                repeat detection, minidump parser, sensor recorder,
                crash history (SQLite)
    tests/      pytest tests
    gui.py      main window
    main.py     background check, shows a message about new crashes

## Download

Get the latest `WhyDidItCrash.exe` from the [Releases](../../releases) page
and run it. No installation or Python required.


## How to use

1. Run `WhyDidItCrash.exe`
2. Choose a period and press **Проверить**
3. Read the summary, then select an incident in the list to see the explanation
4. Press **Разобрать минидампы** to add details from minidumps (Windows will ask
   for administrator rights)




## Roadmap

- [ ] AI explanations for stop codes missing from the reference
- [ ] System metrics (CPU, RAM) before a crash
- [ ] Web dashboard