# WhyDidItCrash

Windows tool that finds out why your PC crashed. It reads the Windows
Event Log, detects blue screens (BSOD) and unexpected shutdowns, and
explains the stop code in plain language.

![Dashboard with the crash timeline and an explanation of the selected crash](docs/dashboard.png)

The interface is in Russian. Screenshots show demo data.

## Features

- Reads crash events (ID 41, 1001 and 6008) from the Windows System event log
- Parses the bugcheck stop code and its parameters
- Groups related events into incidents (BSOD, power button hold,
  or shutdown without a blue screen)
- Explains 47 common stop codes: what happened, likely causes, what to check
- Reads minidumps without a debugger: exact crash time, failed module, third-party
  drivers on the stack (asks for administrator rights)
- Records temperature, memory and load in the background (off by default) and shows
  the last minutes before a crash
- Shows everything on a local web dashboard: crash timeline, explanations, sensor charts
- Optional AI assistant (Google Gemini, your own API key) that suggests a likely cause
  and answers questions about a crash
- Finds repeating crashes: same stop code, same place in the code
- Keeps a local crash history, so old crashes stay visible after Windows clears the log

## Screenshots

Temperature, load and memory in the last minutes before a crash:

![Sensor charts before a crash with a warning about a hot graphics card](docs/sensors.png)

The AI assistant shows what will be sent before you send it:

![AI assistant with a preview of the text to be sent](docs/assistant.png)

## Requirements

- Windows 10/11
- Python 3.12+

## Quick start

    python -m venv .venv
    .venv\Scripts\activate
    pip install -r requirements.txt
    python gui.py

The dashboard opens in your browser. It works offline (except the AI assistant) and is available only on this
computer (`127.0.0.1`). The program stops by itself after you close the page.

`python main.py` checks the log without a window and shows a message only when
there are new crashes.

Background recording is turned on with a switch on the page and starts with Windows. It takes
a sample every 5 seconds and keeps 7 days in `%LOCALAPPDATA%\WhyDidItCrash\metrics.db`.

The history is stored in `%LOCALAPPDATA%\WhyDidItCrash\history.db` (SQLite, no
server needed). Delete the file to clear it.

## AI assistant

Create a key in [Google AI Studio](https://aistudio.google.com/apikey) and paste it into
the assistant block of any crash card. The program works without it.

- Nothing is sent until you press the button, and you see the text before it is sent
- File paths, the Windows user name and the computer name are removed
- The key is encrypted with Windows DPAPI, stored only on this computer and sent only to Google
- Answers are saved in the local history. They are guesses and can be wrong

Google may use free tier requests to improve its products, and its staff may read them. Read the
[Gemini API terms](https://ai.google.dev/gemini-api/terms): users must be 18 or older, and
apps offered to users in the EEA, Switzerland or the UK must use the paid tier.

## Tests

    python -m pytest

## Build

    pyinstaller --onefile --windowed --name WhyDidItCrash --add-data "web;web" gui.py

## Project structure

    backend/    event reader, parser, incident grouping, stop code reference,
                repeat detection, minidump parser, sensor recorder,
                crash history (SQLite), local web server, Gemini client
    web/        dashboard page (HTML, CSS, JavaScript, no dependencies)
    tests/      pytest tests
    docs/       screenshots for this file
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

- [x] AI explanations for stop codes missing from the reference
- [x] System metrics (CPU, RAM) before a crash
- [x] Web dashboard