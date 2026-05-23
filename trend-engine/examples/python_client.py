#!/usr/bin/env python3
"""
Sample Python client for Trend Engine gRPC service.

This demonstrates how to call the Trend Engine API from Python.
"""

import grpc
import sys
import time
from typing import Dict, Any

# Add parent directory to path to import generated proto files
sys.path.insert(0, '../src/grpc_server')

try:
    import trend_pb2
    import trend_pb2_grpc
except ImportError:
    print("ERROR: Protobuf files not generated!")
    print("Run 'make proto' first or build the Docker image.")
    sys.exit(1)


class TrendEngineClient:
    """Client for Trend Engine gRPC service."""

    def __init__(self, host: str = "localhost", port: int = 50051):
        """Initialize client connection.

        Args:
            host: Server hostname
            port: Server port (default: 50051)
        """
        self.address = f"{host}:{port}"
        self.channel = grpc.insecure_channel(self.address)
        self.stub = trend_pb2_grpc.TrendEngineStub(self.channel)
        print(f"✅ Connected to Trend Engine at {self.address}")

    def get_prediction(
        self,
        symbol: str,
        exchange: str = "binance",
        timeframe: str = "1h",
        horizon: int = 6,
        model_type: str = "ensemble"
    ) -> Dict[str, Any]:
        """Get price prediction for a symbol.

        Args:
            symbol: Trading pair (e.g., "BTC/USDT")
            exchange: Exchange name
            timeframe: Candle timeframe (e.g., "1h", "4h", "1d")
            horizon: Prediction horizon (number of periods ahead)
            model_type: Model to use ("lstm", "xgboost", "lightgbm", "ensemble")

        Returns:
            Dictionary with prediction results
        """
        request = trend_pb2.PredictionRequest(
            symbol=symbol,
            exchange=exchange,
            timeframe=timeframe,
            horizon=horizon,
            model_type=model_type
        )

        try:
            response = self.stub.GetPrediction(request)

            result = {
                "symbol": response.symbol,
                "predicted_price": response.predicted_price,
                "current_price": response.current_price,
                "price_change_pct": response.price_change_pct,
                "confidence": response.confidence,
                "direction": response.direction,
                "timestamp": response.timestamp,
                "model_used": response.model_used,
                "model_predictions": dict(response.model_predictions)
            }

            print(f"\n📊 Prediction for {symbol}:")
            print(f"   Current Price: ${result['current_price']:.2f}")
            print(f"   Predicted Price: ${result['predicted_price']:.2f}")
            print(f"   Change: {result['price_change_pct']:+.2f}%")
            print(f"   Direction: {result['direction']}")
            print(f"   Confidence: {result['confidence']:.1%}")

            return result

        except grpc.RpcError as e:
            print(f"❌ RPC Error: {e.code()}: {e.details()}")
            raise

    def get_signal(
        self,
        symbol: str,
        exchange: str = "binance",
        timeframe: str = "1h"
    ) -> Dict[str, Any]:
        """Get trading signal for a symbol.

        Args:
            symbol: Trading pair
            exchange: Exchange name
            timeframe: Candle timeframe

        Returns:
            Dictionary with signal and indicators
        """
        request = trend_pb2.SignalRequest(
            symbol=symbol,
            exchange=exchange,
            timeframe=timeframe
        )

        try:
            response = self.stub.GetSignal(request)

            result = {
                "symbol": response.symbol,
                "signal": response.signal,
                "confidence": response.confidence,
                "expected_return": response.expected_return,
                "reason": response.reason,
                "timestamp": response.timestamp,
                "indicators": {
                    "rsi": response.indicators.rsi,
                    "macd": response.indicators.macd,
                    "macd_signal": response.indicators.macd_signal,
                    "bb_position": response.indicators.bb_position,
                    "atr": response.indicators.atr,
                    "adx": response.indicators.adx,
                }
            }

            print(f"\n📈 Signal for {symbol}:")
            print(f"   Signal: {result['signal']}")
            print(f"   Confidence: {result['confidence']:.1%}")
            print(f"   Expected Return: {result['expected_return']:+.2%}")
            print(f"   Reason: {result['reason']}")
            print(f"\n   Technical Indicators:")
            print(f"   - RSI: {result['indicators']['rsi']:.2f}")
            print(f"   - MACD: {result['indicators']['macd']:.2f}")
            print(f"   - ADX: {result['indicators']['adx']:.2f}")

            return result

        except grpc.RpcError as e:
            print(f"❌ RPC Error: {e.code()}: {e.details()}")
            raise

    def get_batch_predictions(
        self,
        symbols: list,
        exchange: str = "binance",
        timeframe: str = "1h"
    ) -> list:
        """Get predictions for multiple symbols.

        Args:
            symbols: List of trading pairs
            exchange: Exchange name
            timeframe: Candle timeframe

        Returns:
            List of prediction results
        """
        requests = [
            trend_pb2.PredictionRequest(
                symbol=symbol,
                exchange=exchange,
                timeframe=timeframe,
                horizon=6,
                model_type="ensemble"
            )
            for symbol in symbols
        ]

        batch_request = trend_pb2.BatchPredictionRequest(requests=requests)

        try:
            response = self.stub.GetBatchPredictions(batch_request)

            results = []
            print(f"\n📊 Batch Predictions for {len(symbols)} symbols:")

            for pred in response.predictions:
                result = {
                    "symbol": pred.symbol,
                    "predicted_price": pred.predicted_price,
                    "current_price": pred.current_price,
                    "price_change_pct": pred.price_change_pct,
                    "direction": pred.direction,
                    "confidence": pred.confidence
                }
                results.append(result)

                print(f"   {pred.symbol}: ${pred.predicted_price:.2f} "
                      f"({pred.price_change_pct:+.2f}%) - {pred.direction}")

            return results

        except grpc.RpcError as e:
            print(f"❌ RPC Error: {e.code()}: {e.details()}")
            raise

    def get_model_metrics(
        self,
        symbol: str,
        model_type: str = "ensemble"
    ) -> Dict[str, Any]:
        """Get model performance metrics.

        Args:
            symbol: Trading pair
            model_type: Model type

        Returns:
            Dictionary with metrics
        """
        request = trend_pb2.MetricsRequest(
            symbol=symbol,
            model_type=model_type
        )

        try:
            response = self.stub.GetModelMetrics(request)

            result = {
                "model_type": response.model_type,
                "rmse": response.rmse,
                "mae": response.mae,
                "r2_score": response.r2_score,
                "directional_accuracy": response.directional_accuracy,
                "last_trained": response.last_trained,
                "training_samples": response.training_samples
            }

            print(f"\n📈 Model Metrics for {symbol} ({model_type}):")
            print(f"   RMSE: {result['rmse']:.4f}")
            print(f"   MAE: {result['mae']:.4f}")
            print(f"   R² Score: {result['r2_score']:.4f}")
            print(f"   Directional Accuracy: {result['directional_accuracy']:.1%}")
            print(f"   Training Samples: {result['training_samples']}")

            return result

        except grpc.RpcError as e:
            print(f"❌ RPC Error: {e.code()}: {e.details()}")
            raise

    def train_model(
        self,
        symbol: str,
        exchange: str = "binance",
        model_type: str = "ensemble",
        force_retrain: bool = False
    ) -> Dict[str, Any]:
        """Trigger model training.

        Args:
            symbol: Trading pair to train on
            exchange: Exchange name
            model_type: Model to train
            force_retrain: Force retraining even if model exists

        Returns:
            Dictionary with training results
        """
        request = trend_pb2.TrainingRequest(
            symbol=symbol,
            exchange=exchange,
            model_type=model_type,
            force_retrain=force_retrain
        )

        try:
            print(f"\n🔄 Starting training for {symbol}...")
            start = time.time()

            response = self.stub.TrainModel(request)
            duration = time.time() - start

            result = {
                "success": response.success,
                "message": response.message,
                "duration": response.training_duration_seconds,
                "metrics": {
                    "rmse": response.metrics.rmse,
                    "mae": response.metrics.mae,
                    "r2_score": response.metrics.r2_score,
                    "directional_accuracy": response.metrics.directional_accuracy
                } if response.metrics else None
            }

            if result["success"]:
                print(f"✅ Training completed in {result['duration']}s")
                print(f"   {result['message']}")
                if result["metrics"]:
                    print(f"   RMSE: {result['metrics']['rmse']:.4f}")
                    print(f"   MAE: {result['metrics']['mae']:.4f}")
                    print(f"   R²: {result['metrics']['r2_score']:.4f}")
            else:
                print(f"❌ Training failed: {result['message']}")

            return result

        except grpc.RpcError as e:
            print(f"❌ RPC Error: {e.code()}: {e.details()}")
            raise

    def close(self):
        """Close the gRPC channel."""
        self.channel.close()
        print("✅ Connection closed")


def main():
    """Example usage of the Trend Engine client."""

    print("=" * 60)
    print("Trend Engine gRPC Client - Example Usage")
    print("=" * 60)

    # Initialize client
    client = TrendEngineClient(host="localhost", port=50051)

    try:
        # Example 1: Get single prediction
        print("\n1. Single Prediction Example")
        print("-" * 60)
        client.get_prediction(
            symbol="BTC/USDT",
            exchange="binance",
            timeframe="1h",
            horizon=6
        )

        # Example 2: Get trading signal
        print("\n2. Trading Signal Example")
        print("-" * 60)
        client.get_signal(
            symbol="ETH/USDT",
            exchange="binance",
            timeframe="4h"
        )

        # Example 3: Batch predictions
        print("\n3. Batch Predictions Example")
        print("-" * 60)
        symbols = ["BTC/USDT", "ETH/USDT", "SOL/USDT"]
        client.get_batch_predictions(symbols, exchange="binance")

        # Example 4: Model metrics
        print("\n4. Model Metrics Example")
        print("-" * 60)
        client.get_model_metrics(
            symbol="BTC/USDT",
            model_type="ensemble"
        )

        # Example 5: Train model (commented out - takes time)
        # print("\n5. Model Training Example")
        # print("-" * 60)
        # client.train_model(
        #     symbol="BTC/USDT",
        #     exchange="binance",
        #     force_retrain=True
        # )

    except Exception as e:
        print(f"\n❌ Error: {e}")

    finally:
        # Clean up
        client.close()

    print("\n" + "=" * 60)
    print("Examples completed!")
    print("=" * 60)


if __name__ == "__main__":
    main()
