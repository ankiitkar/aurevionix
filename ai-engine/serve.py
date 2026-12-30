import os
from pathlib import Path
from dotenv import dotenv_values
import uvicorn

if __name__ == "__main__":
    root = Path(__file__).resolve().parent
    os.chdir(root)
    for name, value in {
        **dotenv_values("../backend/.env"),
        **dotenv_values(".env"),
    }.items():
        if value and name in {
            "WEB_ORIGIN",
            "DATABASE_URL",
            "RESEARCH_KEY",
            "AVX_WORKERS",
            "AVX_DATA",
            "AVX_FINBERT",
            "MLFLOW_TRACKING_URI",
        }:
            os.environ.setdefault(name, value)
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    os.environ["MLFLOW_ENABLE_TELEMETRY"] = "false"
    os.environ["MLFLOW_DISABLE_AGENT_HINT"] = "1"
    uvicorn.run("server:app", host="127.0.0.1", port=8011, workers=1)
