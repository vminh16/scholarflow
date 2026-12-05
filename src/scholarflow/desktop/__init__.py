"""Desktop mode: one long-running backend behind the Tauri window.

The Tauri shell (desktop/src-tauri) only spawns `scholarflow desktop`, waits for its READY line
and points a window at it. Everything else lives here, in Python, so it is testable:

    catalog   which model files exist and where to download them
    download  resumable, checksum-verified download
    gpu       which GPUs llama.cpp's Vulkan build can see
    runtime   setup state machine, the llama-server process and the open book
    app       HTTP routes for the home screen, dispatching reader routes to the open book
"""
