#!/bin/bash
# Training script for Trend Engine ML models

set -e

cd /app

# Default symbols if not provided
TRAIN_SYMBOLS="${TRAIN_SYMBOLS:-BTC-USD,ETH-USD,SOL-USD}"

export TRAIN_SYMBOLS="$TRAIN_SYMBOLS"

echo "Starting training for symbols: $TRAIN_SYMBOLS"
python -m src.trainer
