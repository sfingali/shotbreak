# Shotbreak

AI-powered screenplay breakdown tool with physical description generation for consistent image prompting, Movie Magic Scheduling (MMS) export, and multi-LLM support.

## Installation

```bash
# Core engine + CLI (Fountain, FDX, Fade In import; FDX, Fade In, CSV, MMS .sex/.MMS10 exports)
pip install -e .

# With FastAPI web review UI
pip install -e ".[web]"

# With PDF screenplay import (pymupdf) and PDF breakdown sheet export (reportlab)
pip install -e ".[pdf]"

# Everything
pip install -e ".[web,pdf]"
```

## Quick Start

```bash
shotbreak import-script /path/to/script.fountain -n "My Film"
shotbreak run 1 --passes extract --provider deepseek
shotbreak export 1 --format sex,fdx,fadein,csv
shotbreak serve
```

Open http://localhost:8190

## Features

- **Import** — Fountain (`.fountain`), Final Draft (`.fdx`), Fade In (`.fadein` OSF ZIP archives & XML via `open-fdx-toolkit`), and text-layer PDF (`.pdf` with `shotbreak[pdf]`)
- **Breakdown** — AI-powered element extraction (cast, props, wardrobe, locations, VFX, 18 categories)
- **Physical Descriptions** — Two-phase character bible + per-scene rendering with continuity tracking and version history
- **Hierarchical Settings** — Global → location → group cascading with dependency tracking and staleness detection
- **Exports** — Movie Magic Scheduling (`.sex` via `pyoms`, `.MMS10` XML; pass `--strict-mms` to refuse inferred fields), Final Draft (`.fdx`), Fade In (`.fadein`), CSV (`_scenes.csv`, `_elements.csv`), and PDF breakdown sheets (`_breakdown.pdf` with `shotbreak[pdf]`)
- **Web UI** — SPA with scene navigator, element grid, category filtering, extraction controls, and optional `SHOTBREAK_API_KEY` (`X-API-Key`) protection across `/api/*`
- **Multi-LLM** — DeepSeek, Anthropic, OpenAI, or local OpenAI-compatible endpoints

## Commands

```
shotbreak import-script PATH [-n NAME]     Import a screenplay (.fountain, .fdx, .fadein, .pdf)
shotbreak status                           List projects
shotbreak run PROJECT_ID --passes extract  Run AI breakdown
shotbreak export PROJECT_ID --format sex,fdx,fadein,csv,pdf [--strict-mms]  Export breakdown
shotbreak bible PROJECT_ID -e ELEMENT_ID   Build character bible
shotbreak describe PROJECT_ID -e ELEMENT_ID  Generate per-scene descriptions
shotbreak setting PROJECT_ID --scope location --key CABIN --value "..."  Set hierarchical settings
shotbreak serve                            Start web UI (set SHOTBREAK_API_KEY for non-localhost access)
```

## Configuration

Create `config.yaml` (see `config.yaml.example`):

```yaml
providers:
  deepseek:
    kind: openai_compatible
    api_key: "${DEEPSEEK_API_KEY}"
    base_url: "https://api.deepseek.com/v1"
    model: "deepseek-chat"

default_provider: "deepseek"
```

Environment variables:
- `DEEPSEEK_API_KEY`, `ANTHROPIC_API_KEY`, `OPENAI_API_KEY` — LLM provider keys
- `SHOTBREAK_API_KEY` — Optional shared secret required as `X-API-Key` on all `/api/*` endpoints (when unset, `/api/*` accepts loopback clients only)

## License

MIT
