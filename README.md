# Explain Research Paper

An agent skill that turns an arXiv URL, a local PDF, or one section of a paper into a silent, self-explanatory [Manim](https://www.manim.community/) video, rendered locally.

Your coding agent reads the paper, plans a lesson that connects each idea to the terms and contributions of the paper, with page and equation references, writes the scenes, renders them, inspects the frames, and joins the clips. The skill needs no separate model API key, server, or cloud renderer.

## Requirements

- Python and Manim Community (tested with Python 3.12 and Manim 0.22.1)
- FFmpeg, including `ffprobe`
- Poppler, for `pdftotext`
- bubblewrap (Linux), which isolates generated code during renders
- LaTeX (recommended, for typeset equations)

On Debian or Ubuntu:

```sh
sudo apt install bubblewrap ffmpeg poppler-utils build-essential python3-dev python3-venv pkg-config libcairo2-dev libpango1.0-dev
sudo apt install texlive texlive-latex-extra dvisvgm   # optional: LaTeX
```

For other systems, see the [Manim installation guide](https://docs.manim.community/en/stable/installation.html).

## Install

Clone the repository and install Manim:

```sh
git clone https://github.com/H4-MM-3R/explain-research-paper.git
cd explain-research-paper
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Claude Code finds the skill when you start it in this repository. To use the skill in every project, link it into your personal skills directory:

```sh
mkdir -p ~/.claude/skills
ln -s "$PWD/skills/explain-research-paper" ~/.claude/skills/explain-research-paper
```

For other agents that support `SKILL.md`, link or copy `skills/explain-research-paper` into their skills directory.

Activate the environment before starting your agent, so that `python -m manim` works:

```sh
source <path-to-repository>/.venv/bin/activate
```

## Use

```text
/explain-research-paper https://arxiv.org/abs/<paper-id>
```

Or ask in plain words:

```text
Make a video explaining section 3.2 of ./paper.pdf for someone new to the topic.
```

Each job gets its own directory, containing:

| Path | Contents |
| --- | --- |
| `explanation.mp4` | The finished video |
| `lesson.md` | Contributions and terms of the paper, and the scene plan with references |
| `scenes/` | Editable Manim source |
| `clips/` | One rendered draft and final video per scene |
| `logs/` | Timings and render logs of every run |
| `paper.pdf`, `paper.txt` | The source paper and its extracted text |

## Safety

The agent runs Python that it generates. The skill tells it to review that code first. On Linux, renders run in bubblewrap without network access, your home directory or your environment variables. On other systems, run the agent in a sandbox without credentials.

Check the video against the paper before relying on it.

## Repository layout

| Path | Purpose |
| --- | --- |
| `skills/explain-research-paper/` | The skill |
| `├── SKILL.md` | Workflow the agent follows |
| `├── references/` | Setup notes, teaching and quality rules, and visual, animation, rendering, performance, preflight and logging references, read when needed |
| `├── templates/` | Lesson plan, shared visual module that each job copies, and three short example scenes |
| `├── examples/` | Complete lesson plan for "Attention Is All You Need" with two scenes, a plan for Raft, and sketches for a mathematical and a systems paper |
| `├── scripts/lesson.py` | Checks the structure of a lesson plan, and lists where scene code names the official terms (standard library only) |
| `├── scripts/video.py` | Helper with `fetch`, `frames`, `boundaries` and `merge` commands (standard library only) |
| `├── scripts/render.py` | Renders changed scenes and reuses valid clips (standard library only) |
| `├── scripts/preflight.py` | Checks scene code before a render, with the installed Manim as reference |
| `├── scripts/resources.py` | Finds the CPU and memory limits that decide how many scenes render at once |
| `├── scripts/runlog.py` | Run logs and timing summaries (standard library only) |
| `└── agents/openai.yaml` | Display name and description for OpenAI agents |
| `.claude/skills/` | Link that lets Claude Code find the skill in this repository |
| `tests/` | Tests: `python -m unittest discover -s tests` |

## License

Licensed under [Apache-2.0](LICENSE).
