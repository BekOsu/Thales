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

# Proto files should already be generated locally before building
# If not generated, run: python3.12 -m grpc_tools.protoc -I./proto --python_out=./src/grpc_server --grpc_python_out=./src/grpc_server ./proto/trend.proto
# Verify proto files exist
RUN ls -la /app/src/grpc_server/trend_pb2*.py || echo "Warning: Proto files not found"

# Create directories
RUN mkdir -p /app/models /app/logs

# Expose ports
EXPOSE 50051 8085

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
  CMD python -c "import grpc; channel = grpc.insecure_channel('localhost:50051'); channel.unary_unary('/grpc.health.v1.Health/Check')(b'')" || exit 1

# Run the service
CMD ["python", "-m", "src.main"]
