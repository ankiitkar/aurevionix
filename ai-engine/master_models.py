"""Bounded CPU challengers, fitted only on the oldest 30% of sessions."""

import numpy as np
from sklearn.linear_model import LinearRegression, LogisticRegression, SGDClassifier
from sklearn.tree import DecisionTreeClassifier
from sklearn.ensemble import (
    RandomForestClassifier,
    ExtraTreesClassifier,
    GradientBoostingClassifier,
)
from sklearn.svm import LinearSVC
from sklearn.neural_network import MLPClassifier
from sklearn.preprocessing import StandardScaler
from sklearn.neighbors import KNeighborsClassifier
from lightgbm import LGBMClassifier
from xgboost import XGBClassifier
from threadpoolctl import threadpool_limits


def learn(bars, days, signals, cost, threads):
    features = [
        "1.2",
        "1.7",
        "1.8",
        "2.8",
        "3.1",
        "3.6",
        "4.1",
        "4.3",
        "5.10",
        "6.6",
        "7.5",
        "8.7",
        "10.10",
        "11.5",
        "13.2",
        "14.1",
    ]
    X = np.column_stack([signals[k] for k in features])
    c = bars[:, 3]
    X = np.column_stack([X, *[c / np.roll(c, k) - 1 for k in (1, 3, 6, 12)]])
    X[:12, -4:] = 0
    unique = np.unique(days)
    cutoff = unique[len(unique) * 3 // 10]
    rows = np.flatnonzero((days < cutoff) & (days == np.roll(days, -1)))[-6000:]
    ret = (c[rows + 1] / bars[rows + 1, 0] - 1) * 10000
    target = (ret > 0).astype(int)
    if len(np.unique(target)) < 2:
        return {}
    later = days >= cutoff
    out = {}
    models = {
        1: LinearRegression(),
        2: LogisticRegression(),
        3: DecisionTreeClassifier(max_depth=4, min_samples_leaf=35, random_state=42),
        4: RandomForestClassifier(
            n_estimators=32, max_depth=5, random_state=42, n_jobs=1
        ),
        5: ExtraTreesClassifier(
            n_estimators=32, max_depth=5, random_state=42, n_jobs=1
        ),
        6: GradientBoostingClassifier(n_estimators=20, max_depth=2, random_state=42),
        7: XGBClassifier(n_estimators=24, max_depth=3, n_jobs=threads, random_state=42),
        8: LGBMClassifier(
            n_estimators=24, num_leaves=9, n_jobs=threads, verbosity=-1, random_state=42
        ),
        10: LinearSVC(dual=False),
        11: KNeighborsClassifier(n_neighbors=51),
        12: MLPClassifier(
            hidden_layer_sizes=(16,),
            random_state=42,
            max_iter=120,
            early_stopping=True,
            shuffle=False,
        ),
        34: SGDClassifier(loss="log_loss", shuffle=False, random_state=42),
    }
    with threadpool_limits(limits=threads):
        X = StandardScaler().fit(X[rows]).transform(X)
        for number, model in models.items():
            result = np.zeros(len(c), dtype=np.int8)
            model.fit(X[rows], ret if number == 1 else target)
            if number == 1:
                p = model.predict(X[later])
                v = np.sign(p) * (abs(p) > cost)
            elif number == 10:
                v = 2 * model.predict(X[later]) - 1
            else:
                p = model.predict_proba(X[later])[:, 1]
                v = np.where(p > 0.55, 1, np.where(p < 0.45, -1, 0))
            result[later] = v
            out["12." + str(number)] = result
    votes = sum(out.values())
    out["12.36"] = np.where(abs(votes) >= 4, np.sign(votes), 0)
    out["19.13"] = np.where(out["12.36"] * signals["1.30"] > 0, out["12.36"], 0)
    out["19.14"] = np.where(out["12.36"] * signals["8.1"] > 0, out["12.36"], 0)
    return out
