# Explain Research Paper

An agent skill that turns an arXiv URL, a local PDF, or one section of a paper into a silent, self-explanatory [Manim](https://www.manim.community/) video, rendered locally.

Your coding agent reads the paper, plans a lesson with page and equation references, writes the scenes, renders them, inspects the frames, and joins the clips. The skill needs no separate model API key, server, or cloud renderer.

## Requirements

- Python and Manim Community (tested with Python 3.12 and Manim 0.22.1)
- FFmpeg, including `ffprobe`
- Poppler, for `pdftotext`
- LaTeX (recommended, for typeset equations)

On Debian or Ubuntu:

```sh
sudo apt install ffmpeg poppler-utils build-essential python3-dev python3-venv pkg-config libcairo2-dev libpango1.0-dev
sudo apt install texlive texlive-latex-extra dvisvgm   # optional: LaTeX
```

For other systems, see the [Manim installation guide](https://docs.manim.community/en/stable/installation.html).

## Install

For Claude Code, clone the repository into your skills directory:

```sh
git clone https://github.com/H4-MM-3R/explain-research-paper.git ~/.claude/skills/explain-research-paper
cd ~/.claude/skills/explain-research-paper
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

For other agents that support `SKILL.md`, clone it into their skills directory instead.

Activate the environment before starting your agent, so that `python -m manim` works:

```sh
source ~/.claude/skills/explain-research-paper/.venv/bin/activate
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
| `lesson.md` | Scene plan with references to the paper |
| `scenes/` | Editable Manim source |
| `clips/` | One rendered video per scene |
| `paper.pdf`, `paper.txt` | The source paper and its extracted text |

## Safety

The agent runs Python that it generates. The skill tells it to review that code and use a sandbox, but does not provide one. Run it without credentials in the environment and with restricted file and network access.

Check the video against the paper before relying on it.

## Repository layout

| Path | Purpose |
| --- | --- |
| `SKILL.md` | Workflow the agent follows |
| `references/` | Setup notes and quality rules, read when needed |
| `scripts/video.py` | Helper with `fetch`, `frames`, and `merge` commands (standard library only) |
| `agents/openai.yaml` | Display name and description for OpenAI agents |

## License

Licensed under [Apache-2.0](LICENSE).
