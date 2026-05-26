# Multi-stage build for Trend Engine Service
FROM python:3.12-slim AS base

# Install system dependencies
RUN apt-get update && apt-get install -y \
    build-essential \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Set working directory
WORKDIR /app

# Copy requirements
COPY requirements.txt .

# Install Python dependencies
RUN pip install --no-cache-dir -r requirements.txt

# Copy source code
COPY . .

# Regenerate proto stubs using the installed grpcio-tools (ensures version match)
RUN python -m grpc_tools.protoc \
    -I/app/proto \
    --python_out=/app/src/grpc_server \
    --grpc_python_out=/app/src/grpc_server \
    /app/proto/trend_engine.proto && \
    sed -i 's/^import trend_engine_pb2/from . import trend_engine_pb2/' /app/src/grpc_server/trend_engine_pb2_grpc.py

# Create directories
RUN mkdir -p /app/models /app/logs

# Expose ports: gRPC on 50051, HTTP on 8001
EXPOSE 50051 8001

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=3 \
  CMD curl -f http://localhost:8001/health || exit 1

# Run the service
CMD ["python", "-m", "src.main"]
