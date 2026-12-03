# Manage content processing in the local web UI

Start the application on your Mac Pro:

```sh
python3 -m sme_context --data "$HOME/.sme-context" serve --port 8765
```

Open `http://127.0.0.1:8765` and choose **Processing**. This is a local browser interface, not a hosted service, and needs no LLM. The terminal remains the server process; Ctrl-C pauses active ingestion and stops it.

## Processing controls

1. Enter the source folder's path **on that Mac**, such as `/Volumes/Knowledge/Work`, and an optional collection label.
2. Choose whether to recheck hashes or retire missing sources. Leave retirement off for a first import or uncertain mount.
3. Select **Queue scan**. Jobs run one at a time. Sources are read in place; the browser does not upload 50 GB of files.
4. Watch the job state, current/last file, files processed during the current attempt, final counters and error events. The job list refreshes while the Processing tab is open. Progress is a file count; the application does not invent an ETA or whole-corpus percentage.
5. Use **Pause**, **Resume** or **Cancel**. Completed source indexing is retained. Resume rescans the root, skips unchanged completed files and retries incomplete work. It is not byte-level continuation halfway through a PDF.

Pause/cancel terminate the isolated ingestion process group on macOS, including an active PDF extractor. SQLite keeps committed work; an unfinished source revision stays unsearchable until a later successful retry. Queued jobs can also be paused or cancelled. Cancelling a job does not delete sources or already indexed evidence.

Job states include `queued`, `running`, `pausing`, `paused`, `completed`, `completed_with_errors`, `failed`, `cancelling`, `cancelled` and `interrupted`. A completed scan with extraction errors exposes its counters and can be resumed to retry. A lock conflict with an independently running CLI writer fails visibly; stop that writer and resume the job.

## Persistence and restart

The queue, progress events and final reports are stored with the local SQLite catalogue. Closing the browser tab does not stop the server or processing. Stopping the server pauses active work and leaves queued jobs in the queue. Starting it again resumes queued work; paused jobs remain paused until you choose Resume.

An abrupt server crash marks unfinished running work `interrupted` on restart. Its worker checks that the parent still exists and stops its isolated process group if the manager disappears. Resume the interrupted job after restarting. One job manager can own a store at a time.

`python3 -m sme_context jobs` also shows the persisted queue in the terminal. This release provides a web processing interface and CLI commands, rather than a separate interactive terminal TUI.

## Other screens

- **Search & context:** find passages and copy a cited context bundle for authoring.
- **Context graph:** inspect reviewed relationships and source mentions. Entity/assertion curation uses the CLI in this release.
- **Catalogue health:** filter errors, empty/OCR-needed files, unsupported legacy formats, oversize files, pending/retired documents and successful sources.

The progress viewer shows up to the latest 100 events. The events API supports an `after` cursor for further inspection; persistent history is retained. Job lists show the latest 100 jobs. The UI/API has no bulk source upload, remote file picker, remote access or multi-user permissions. The source folder must be mounted and readable by the server account.

Processing actions require the local UI's per-session token and matching Host/Origin checks. The service binds to loopback. The HTTP/rendered-browser path could not be exercised in this session because loopback binding was denied; API logic and real processing worker/pause/resume/persistence paths are tested separately. Use this page as the target-machine UI acceptance checklist.
