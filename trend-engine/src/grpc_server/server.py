"""gRPC server implementation for Trend Engine — mirrors HTTP API logic."""

import grpc
import time
import uuid
from concurrent import futures
from loguru import logger

from . import trend_engine_pb2
from . import trend_engine_pb2_grpc
from ..api import _run_inference, SYMBOL_MAP, _fetch_features


class TrendEngineServicer(trend_engine_pb2_grpc.TrendEngineServiceServicer):
    """Implementation of TrendEngineService gRPC endpoints."""

    def GetSignal(self, request: trend_engine_pb2.SignalRequest, context) -> trend_engine_pb2.SignalResponse:
        """Get trading signal for a symbol."""
        try:
            symbol = request.symbol
            yf_symbol = SYMBOL_MAP.get(symbol.upper(), symbol.upper())

            logger.info(f"gRPC GetSignal: {symbol} (mapped to {yf_symbol})")

            signal_data = _run_inference(yf_symbol)

            response = trend_engine_pb2.SignalResponse(
                signal_id=signal_data["id"],
                symbol=signal_data["symbol"],
                signal=signal_data["signal"],
                confidence=signal_data["confidence"],
                predicted_price=signal_data.get("predicted_price", 0.0),
                current_price=signal_data.get("current_price", 0.0),
                price_change_percent=signal_data.get("price_change_percent", 0.0),
                model=signal_data["model"],
                timestamp=int(time.time()),
                indicators={k: v for k, v in signal_data.get("indicators", {}).items()},
            )

            logger.info(f"gRPC GetSignal response: {response.signal} (conf={response.confidence})")
            return response

        except Exception as e:
            logger.error(f"gRPC GetSignal error: {e}")
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return trend_engine_pb2.SignalResponse()

    def GetIndicators(self, request: trend_engine_pb2.IndicatorsRequest, context) -> trend_engine_pb2.IndicatorsResponse:
        """Get technical indicators for a symbol."""
        try:
            symbol = request.symbol
            yf_symbol = SYMBOL_MAP.get(symbol.upper(), symbol.upper())

            logger.info(f"gRPC GetIndicators: {symbol} (mapped to {yf_symbol})")

            result = _fetch_features(yf_symbol)
            if result is None:
                context.set_code(grpc.StatusCode.UNAVAILABLE)
                context.set_details("Failed to fetch market data")
                return trend_engine_pb2.IndicatorsResponse()

            X, feature_cols = result
            raw_last = X[-1]
            indicators = {col.lower(): float(raw_last[i]) for i, col in enumerate(feature_cols)}

            response = trend_engine_pb2.IndicatorsResponse(
                symbol=symbol,
                indicators=indicators,
                timestamp=int(time.time()),
            )

            logger.info(f"gRPC GetIndicators response: {len(indicators)} indicators")
            return response

        except Exception as e:
            logger.error(f"gRPC GetIndicators error: {e}")
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return trend_engine_pb2.IndicatorsResponse()

    def BatchPredict(self, request: trend_engine_pb2.BatchPredictRequest, context) -> trend_engine_pb2.BatchPredictResponse:
        """Batch prediction for multiple symbols."""
        try:
            logger.info(f"gRPC BatchPredict: {len(request.symbols)} symbols")

            predictions = []
            for symbol in request.symbols:
                signal_request = trend_engine_pb2.SignalRequest(
                    symbol=symbol,
                    exchange=request.exchange,
                    timeframe=request.timeframe,
                    user_id=request.user_id,
                )
                signal_response = self.GetSignal(signal_request, context)
                predictions.append(signal_response)

            response = trend_engine_pb2.BatchPredictResponse(
                predictions=predictions,
                timestamp=int(time.time()),
                total_count=len(predictions),
            )

            logger.info(f"gRPC BatchPredict response: {len(predictions)} predictions")
            return response

        except Exception as e:
            logger.error(f"gRPC BatchPredict error: {e}")
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return trend_engine_pb2.BatchPredictResponse()

    def Health(self, request: trend_engine_pb2.HealthRequest, context) -> trend_engine_pb2.HealthResponse:
        """Health check endpoint."""
        response = trend_engine_pb2.HealthResponse(
            healthy=True,
            service_name="trend-engine",
            version="1.0.0",
            timestamp=int(time.time()),
            metadata={
                "grpc_port": "50051",
                "http_port": "8001",
                "status": "running",
            },
        )
        logger.debug("gRPC Health check")
        return response

    def GetModelInfo(self, request: trend_engine_pb2.ModelInfoRequest, context) -> trend_engine_pb2.ModelInfoResponse:
        """Get model information for a symbol."""
        try:
            symbol = request.symbol
            yf_symbol = SYMBOL_MAP.get(symbol.upper(), symbol.upper())

            logger.info(f"gRPC GetModelInfo: {yf_symbol}")

            response = trend_engine_pb2.ModelInfoResponse(
                symbol=symbol,
                available_models=["xgboost_v1"],
                model_weights={"xgboost_v1": 1.0},
                last_trained=int(time.time()),
            )

            return response

        except Exception as e:
            logger.error(f"gRPC GetModelInfo error: {e}")
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return trend_engine_pb2.ModelInfoResponse()


class TrendEngineServer:
    """gRPC server for Trend Engine on port 50051."""

    def __init__(self):
        """Initialize gRPC server."""
        self.server = None
        self.servicer = TrendEngineServicer()
        logger.info("TrendEngineServer initialized")

    def start(self):
        """Start the gRPC server on port 50051."""
        self.server = grpc.server(futures.ThreadPoolExecutor(max_workers=10))

        trend_engine_pb2_grpc.add_TrendEngineServiceServicer_to_server(
            self.servicer, self.server
        )

        server_address = "[::]:50051"
        self.server.add_insecure_port(server_address)
        self.server.start()

        logger.info("gRPC server started on port 50051")

    def wait_for_termination(self):
        """Wait for server termination."""
        if self.server:
            self.server.wait_for_termination()

    def stop(self, grace_period: int = 30):
        """Stop the gRPC server."""
        if self.server:
            logger.info(f"Stopping gRPC server (grace period: {grace_period}s)")
            self.server.stop(grace_period)
            logger.info("gRPC server stopped")
