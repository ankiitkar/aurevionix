import numpy as np
import joblib
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import Ridge


def temporal(x, y, z, cfg, path, epochs):
    import torch as t
    from torch import nn

    t.manual_seed(42)
    t.set_num_threads(cfg["cpu"])
    device = "cpu"
    if cfg["gpu"]:
        if not t.cuda.is_available():
            raise ValueError("CUDA unavailable")
        t.cuda.set_per_process_memory_fraction(cfg["gpu"] / 100)
        device = "cuda"
    scale = StandardScaler().fit(x)

    class Net(nn.Module):
        def __init__(self):
            super().__init__()
            self.gru = nn.GRU(x.shape[1], 16, batch_first=True)
            self.head = nn.Linear(16, 4)

        def forward(self, a):
            return self.head(self.gru(a)[0][:, -1])

    net = Net().to(device)
    opt = t.optim.Adam(net.parameters(), lr=0.002)

    def windows(a):
        return (
            t.tensor(np.pad(scale.transform(a), ((15, 0), (0, 0))), dtype=t.float32)
            .unfold(0, 16, 1)
            .transpose(1, 2)
        )

    data = windows(x)
    regime = np.quantile(y, [0.25, 0.75])
    target = t.tensor(y, dtype=t.float32)
    labels = t.tensor(np.digitize(y, regime), dtype=t.long)
    for epoch in range(epochs):
        for i in range(0, len(y), 256):
            out = net(data[i : i + 256].to(device))
            loss = nn.functional.smooth_l1_loss(
                out[:, 0], target[i : i + 256].to(device)
            ) + 0.2 * nn.functional.cross_entropy(
                out[:, 1:], labels[i : i + 256].to(device)
            )
            opt.zero_grad()
            loss.backward()
            opt.step()
        if path:
            t.save(
                {"state": net.state_dict(), "epoch": epoch, "regime": regime.tolist()},
                path / "checkpoint.pt",
            )
    net.eval()
    if path:
        t.jit.trace(net, data[:1].to(device)).save(str(path / "network.pt"))
        joblib.dump(scale, path / "scale.joblib")
    with t.no_grad():
        out = t.cat([net(b.to(device)).cpu() for b in windows(z).split(512)]).numpy()
        if path:
            np.save(path / "regime.npy", out[:, 1:].argmax(1))
        return out[:, 0]


def fit(x, y, z, cfg, param, path=None):
    name = cfg["model"]
    if name == "ensemble":
        predictions = []
        for child, param in [("ridge", 10), ("lightgbm", 16)]:
            dest = path / child if path else None
            if dest:
                dest.mkdir()
            predictions.append(fit(x, y, z, dict(cfg, model=child), param, dest))
        return np.mean(predictions, axis=0)
    if name == "gru":
        return temporal(x, y, z, cfg, path, param)
    if name == "ridge":
        model = make_pipeline(StandardScaler(), Ridge(alpha=param))
    elif name == "lightgbm":
        from lightgbm import LGBMRegressor

        model = LGBMRegressor(
            num_leaves=param, n_jobs=cfg["cpu"], random_state=42, verbosity=-1
        )
    elif name == "xgboost":
        from xgboost import XGBRegressor

        model = XGBRegressor(max_depth=param, n_jobs=cfg["cpu"], random_state=42)
    elif name == "pysr":
        from pysr import PySRRegressor

        model = PySRRegressor(
            niterations=param,
            parallelism="serial",
            binary_operators=["+", "-", "*"],
            unary_operators=["tanh"],
            random_state=42,
            deterministic=True,
            progress=False,
            verbosity=0,
            temp_equation_file=True,
        )
        idx = np.linspace(0, len(y) - 1, min(len(y), 20000), dtype=int)
        x, y = x[idx], y[idx]
    model.fit(x, y)
    if path:
        if name == "pysr":
            (path / "formula.txt").write_text(str(model.sympy()))
        else:
            joblib.dump(model, path / "model.joblib")
    return model.predict(z)


def export(path, x, expected):
    import onnxruntime as rt

    rt.disable_telemetry_events()
    import skl2onnx

    model = joblib.load(path / "model.joblib")
    if hasattr(model, "steps"):
        proto = skl2onnx.to_onnx(model, x[:1], target_opset=15)
    else:
        import onnxmltools as tools
        from onnxmltools.convert.common.data_types import FloatTensorType

        convert = (
            tools.convert_lightgbm
            if "lightgbm" in type(model).__module__
            else tools.convert_xgboost
        )
        proto = convert(
            model,
            initial_types=[("features", FloatTensorType([None, x.shape[1]]))],
            target_opset=15,
        )
    raw = proto.SerializeToString()
    options = rt.SessionOptions()
    options.intra_op_num_threads = 1
    sess = rt.InferenceSession(raw, options, providers=["CPUExecutionProvider"])
    actual = sess.run(None, {sess.get_inputs()[0].name: x})[0].reshape(-1)
    np.testing.assert_allclose(actual, expected, rtol=1e-4, atol=1e-5)
    (path / "model.onnx").write_bytes(raw)
    return float(np.max(abs(actual - expected)))
