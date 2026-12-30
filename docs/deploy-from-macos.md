# Deploy from macOS

You can install the Algo scripts on a macOS system and use them to deploy your AlgoVPN to a cloud provider.

## Installation

Algo handles all Python setup automatically. Simply:

1. Get Algo: `git clone https://github.com/trailofbits/algo.git && cd algo`
2. Run Algo: `./algo`

The first time you run `./algo`, [uv](https://docs.astral.sh/uv/) installs the dependencies and downloads Python 3.13 if needed.

## What happens automatically

When you run `./algo` for the first time:
- uv is installed automatically using curl
- uv manages Python 3.13 for Algo
- All required dependencies (Ansible, etc.) are installed
- Your VPN deployment begins

No manual Python installation, virtual environments, or dependency management required!
