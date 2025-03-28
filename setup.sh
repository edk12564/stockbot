#!/bin/bash

main() {
    echo 'installing required packages'

    curl -LsSf https://astral.sh/uv/install.sh | sh
    echo 'installed uv package manager'

    # installing dependencies
    uv sync
    echo 'installed dependencies'

    # install ollama
    curl -fsSL https://ollama.com/install.sh | sh
    echo 'installed ollama deepseek model'
}

main
