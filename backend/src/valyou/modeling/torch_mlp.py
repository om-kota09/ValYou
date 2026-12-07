"""Optional PyTorch tabular MLP challenger (install with the `ml` extra).

Same target, features, cutoffs and splits as the scikit-learn models. Preprocessing
(median imputation + missing indicators + standardization) is fit inside fit() on training
rows only. Early stopping uses the chronologically last 15% of the training rows (rows are
passed in season order), never the validation/calibration/test seasons.
"""

from __future__ import annotations

import io
import time

import numpy as np
from sklearn.base import BaseEstimator, RegressorMixin
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler


def torch_available() -> bool:
    try:
        import torch  # noqa: F401

        return True
    except Exception:
        return False


class TorchMLPRegressor(BaseEstimator, RegressorMixin):
    def __init__(
        self,
        hidden: tuple[int, ...] = (64, 32),
        dropout: float = 0.1,
        lr: float = 1e-3,
        weight_decay: float = 1e-4,
        max_epochs: int = 300,
        patience: int = 25,
        batch_size: int = 256,
        seed: int = 0,
    ):
        self.hidden = hidden
        self.dropout = dropout
        self.lr = lr
        self.weight_decay = weight_decay
        self.max_epochs = max_epochs
        self.patience = patience
        self.batch_size = batch_size
        self.seed = seed

    def _net(self, n_in: int):
        import torch.nn as nn

        layers: list = []
        prev = n_in
        for h in self.hidden:
            layers += [nn.Linear(prev, h), nn.ReLU(), nn.Dropout(self.dropout)]
            prev = h
        layers.append(nn.Linear(prev, 1))
        return nn.Sequential(*layers)

    def fit(self, X, y, sample_weight=None):
        import torch

        torch.manual_seed(self.seed)
        np.random.seed(self.seed)
        torch.set_num_threads(2)
        t0 = time.time()
        X = np.asarray(X, dtype=float)
        y = np.asarray(y, dtype=float)
        w = np.ones(len(y)) if sample_weight is None else np.asarray(sample_weight, dtype=float)
        self.imputer_ = SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True).fit(X)
        Xi = self.imputer_.transform(X)
        self.scaler_ = StandardScaler().fit(Xi)
        Xs = self.scaler_.transform(Xi).astype(np.float32)
        self.y_mean_, self.y_std_ = (
            float(np.average(y, weights=w)),
            float(np.sqrt(np.average((y - np.average(y, weights=w)) ** 2, weights=w)) or 1.0),
        )
        ys = ((y - self.y_mean_) / self.y_std_).astype(np.float32)
        n_val = max(1, int(0.15 * len(ys)))
        tr, va = slice(0, len(ys) - n_val), slice(len(ys) - n_val, len(ys))
        Xt, yt, wt = map(torch.from_numpy, (Xs[tr], ys[tr], w[tr].astype(np.float32)))
        Xv, yv, wv = map(torch.from_numpy, (Xs[va], ys[va], w[va].astype(np.float32)))
        net = self._net(Xs.shape[1])
        opt = torch.optim.AdamW(net.parameters(), lr=self.lr, weight_decay=self.weight_decay)
        gen = torch.Generator().manual_seed(self.seed)
        best, best_state, bad, history = float("inf"), None, 0, []
        for _epoch in range(self.max_epochs):
            net.train()
            perm = torch.randperm(len(yt), generator=gen)
            for i in range(0, len(perm), self.batch_size):
                idx = perm[i : i + self.batch_size]
                opt.zero_grad()
                pred = net(Xt[idx]).squeeze(-1)
                loss = (wt[idx] * (pred - yt[idx]) ** 2).sum() / wt[idx].sum()
                loss.backward()
                opt.step()
            net.eval()
            with torch.no_grad():
                vl = float(((wv * (net(Xv).squeeze(-1) - yv) ** 2).sum() / wv.sum()).item())
            history.append(vl)
            if vl < best - 1e-5:
                best, bad = vl, 0
                best_state = {k: v.clone() for k, v in net.state_dict().items()}
            else:
                bad += 1
                if bad >= self.patience:
                    break
        if best_state is not None:
            net.load_state_dict(best_state)
        self.net_ = net
        self.n_in_ = Xs.shape[1]
        self.training_info_ = {
            "epochs_run": len(history),
            "best_val_loss_std_units": best,
            "train_seconds": round(time.time() - t0, 2),
            "torch_version": torch.__version__,
            "device": "cpu",
            "seed": self.seed,
            "internal_holdout_rows": int(n_val),
        }
        return self

    def predict(self, X):
        import torch

        Xs = self.scaler_.transform(self.imputer_.transform(np.asarray(X, dtype=float))).astype(np.float32)
        self.net_.eval()
        with torch.no_grad():
            out = self.net_(torch.from_numpy(Xs)).squeeze(-1).numpy()
        return out * self.y_std_ + self.y_mean_

    # Checkpointing: weights via state_dict bytes (loaded with weights_only=True).
    def state_bytes(self) -> bytes:
        import torch

        buf = io.BytesIO()
        torch.save(self.net_.state_dict(), buf)
        return buf.getvalue()

    def load_state_bytes(self, data: bytes, n_in: int) -> None:
        import torch

        net = self._net(n_in)
        net.load_state_dict(torch.load(io.BytesIO(data), weights_only=True))
        self.net_ = net
        self.n_in_ = n_in
