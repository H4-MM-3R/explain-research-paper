# Local setup

Required: Python supported by the installed Manim Community version, Manim Community, FFmpeg/ffprobe, Poppler pdftotext. On Linux, bubblewrap (`bwrap`) for isolated renders. LaTeX is recommended for MathTex. Use an existing virtual environment when possible. Consult https://docs.manim.community/en/stable/installation.html for OS-specific native dependencies. On Windows, use a supported environment with tools on PATH (WSL is an alternative). Check each command before proceeding. No model API key is needed by this skill.


Run the rendering process with restricted filesystem/network access and no secrets. `render.py` uses bubblewrap on Linux. On other systems, provide a sandbox yourself. Keep generated scenes separate from the skill directory.
