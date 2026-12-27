"""Offline v1 inference contract for verified ONNX artifacts."""

import numpy as np
import json


def predict(folder, payload):
    import onnxruntime as runtime

    runtime.disable_telemetry_events()
    spec = json.loads((folder / "schema.json").read_text())
    if (
        payload["version"] != 1
        or spec["version"] != 1
        or payload["modelId"] != spec["modelId"]
        or "onnxMaxError" not in spec
    ):
        raise ValueError("Incompatible model or version")
    x = np.asarray(payload["rows"], dtype="float32")
    if (
        x.ndim != 2
        or not 1 <= len(x) <= 4096
        or x.shape[1] != len(spec["features"])
        or payload["features"] != spec["features"]
        or not np.isfinite(x).all()
    ):
        raise ValueError("Feature schema mismatch")
    options = runtime.SessionOptions()
    options.intra_op_num_threads = 1
    session = runtime.InferenceSession(
        str(folder / "model.onnx"), options, providers=["CPUExecutionProvider"]
    )
    output = session.run(None, {session.get_inputs()[0].name: x})[0].reshape(-1)
    if len(output) != len(x) or not np.isfinite(output).all():
        raise ValueError("Invalid predictions")
    return dict(
        version=1,
        modelId=spec["modelId"],
        unit=spec["output"],
        predictions=output.tolist(),
    )
