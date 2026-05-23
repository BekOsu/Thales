#!/bin/bash
# Generate Python gRPC code from proto files

set -e

# Directories
PROTO_DIR="../proto"
OUTPUT_DIR="src/proto"
PYTHON_OUT="./src/proto"

# Create output directory
mkdir -p "$PYTHON_OUT"

echo "Generating Python gRPC code from proto files..."

# Generate Python code from proto
python -m grpc_tools.protoc \
    --proto_path="$PROTO_DIR" \
    --python_out="$PYTHON_OUT" \
    --grpc_python_out="$PYTHON_OUT" \
    "$PROTO_DIR/trend_engine.proto"

echo "Generated gRPC code in $PYTHON_OUT"

# Fix import paths
find "$PYTHON_OUT" -name "*.py" -exec sed -i 's/^\(import.*pb2\)/from . import \1/g' {} \;

echo "Done!"
