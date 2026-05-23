.PHONY: proto clean install test run

# Generate gRPC Python code from proto
proto:
	@echo "Generating gRPC Python code..."
	python3 -m grpc_tools.protoc \
		-I./proto \
		--python_out=./src/grpc_server \
		--grpc_python_out=./src/grpc_server \
		./proto/trend.proto
	@echo "Generated gRPC code in src/grpc_server/"

# Install dependencies
install:
	pip3 install -r requirements.txt

# Clean generated files
clean:
	rm -rf src/grpc_server/*_pb2.py src/grpc_server/*_pb2_grpc.py
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete

# Run tests
test:
	pytest tests/ -v

# Run the service
run:
	python3 -m src.main

# Format code
format:
	black src/ tests/

# Lint code
lint:
	flake8 src/ tests/
	mypy src/

# Build Docker image
docker-build:
	docker build -t unifyai/trend-engine:latest .

# Run Docker container
docker-run:
	docker run -p 50051:50051 -p 8085:8085 --env-file .env unifyai/trend-engine:latest
