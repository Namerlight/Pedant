# Pedant

Uses an electron frontend and a python backend.

## Requirements

Use [uv](https://docs.astral.sh/uv/) for python setup.
* Node.js 22.12 or newer
* Python 3.12 or newer

## Setup

The frontend and backend need to be installed separately.

```bash
cd frontend && npm install
```

```bash
cd backend && uv sync
```

## Run

Start from the frontend directory. Electron starts the backend automatically.

```bash
cd frontend
npm run dev
```

