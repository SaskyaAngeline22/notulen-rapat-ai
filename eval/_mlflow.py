import os
import mlflow


def start(experiment: str, run_name: str | None):
    mlflow.set_tracking_uri(os.getenv("MLFLOW_TRACKING_URI", "http://localhost:5000"))
    mlflow.set_experiment(experiment)
    return mlflow.start_run(run_name=run_name)
