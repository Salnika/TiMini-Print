# Print server

`timiniprint.py --serve` keeps the printer connection open between jobs, so
consecutive prints skip the Bluetooth scan and connection. It renders and sends
one job at a time, in arrival order.

## Start it

```bash
python3 timiniprint.py --setup        # once: saves the printer to the config file
python3 timiniprint.py --serve        # add --debug to log printer messages
```

`--serve` needs a printer model (`--model` or the config file). It connects at
startup, and when the printer is not reachable yet, the next job retries. After
`--idle-timeout` seconds without jobs (default 600, `0` = never) the connection
is closed and the next job reopens it.

## Send jobs

The CLI uses the server automatically when one answers on `--server-port`
(default 8765) for the same printer (same `--serial`/`--bluetooth`/`--model`, if
given). Pass `--no-server` to print directly.

The server listens on `127.0.0.1` only and answers JSON:

| Request | Effect |
| --- | --- |
| `GET /status` | Printer, connection state, jobs done, last error |
| `POST /print` | Print the request body |
| `POST /feed`, `POST /retract` | Move the paper |

The body type comes from `Content-Type` (`text/plain` in UTF-8,
`application/pdf`, `image/png`, `image/jpeg`, `image/gif`, `image/bmp`) or from a
`filename` query parameter. Print options use the config names as query
parameters, for example `darkness=4`, `receipt=1`, `line_spacing=2`,
`text_columns=32`, `text_hard_wrap=1`, `pdf_pages=1-2`, `feed_padding=12`.

```bash
curl --data-binary @ticket.txt -H "Content-Type: text/plain" "http://127.0.0.1:8765/print?receipt=1"
curl --data-binary @ticket.pdf "http://127.0.0.1:8765/print?filename=ticket.pdf&darkness=4"
curl -X POST http://127.0.0.1:8765/feed
curl http://127.0.0.1:8765/status
```

Errors: `400` bad option, `403` request from a web page (an `Origin` header) or
unexpected `Host`, `413` body over 32 MB, `415` unsupported type, `422` the file
cannot be rendered, `502` printer error, `504` the job took too long.

## Start at login (macOS)

Save as `~/Library/LaunchAgents/com.timiniprint.server.plist`, replacing
`/path/to/TiMini-Print`:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>com.timiniprint.server</string>
  <key>ProgramArguments</key>
  <array>
    <string>/path/to/TiMini-Print/.venv/bin/python</string>
    <string>/path/to/TiMini-Print/timiniprint.py</string>
    <string>--serve</string>
  </array>
  <key>RunAtLoad</key>
  <true/>
  <key>KeepAlive</key>
  <true/>
  <key>StandardErrorPath</key>
  <string>/tmp/timiniprint-server.log</string>
</dict>
</plist>
```

Then load it (and `bootout` with the same arguments to stop it):

```bash
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.timiniprint.server.plist
```
