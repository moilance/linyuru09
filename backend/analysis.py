"""Statistical summaries and reproducible baseline predictions for uploaded data."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    balanced_accuracy_score,
    brier_score_loss,
    log_loss,
    roc_auc_score,
)
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler


def dataframe_from_rows(rows: list[dict[str, Any]]) -> pd.DataFrame:
    return pd.DataFrame(rows)


def describe_dataframe(df: pd.DataFrame) -> dict[str, Any]:
    numeric = df.select_dtypes(include=["number"])
    numeric_summary = []
    if not numeric.empty:
        stats = numeric.describe().T
        for column, row in stats.iterrows():
            numeric_summary.append(
                {
                    "column": column,
                    "count": int(row.get("count", 0)),
                    "mean": _number(row.get("mean")),
                    "std": _number(row.get("std")),
                    "min": _number(row.get("min")),
                    "median": _number(row.get("50%")),
                    "max": _number(row.get("max")),
                }
            )
    missing = [
        {
            "column": column,
            "missing": int(value),
            "missing_rate": _number(value / max(len(df), 1), 4),
        }
        for column, value in df.isna().sum().sort_values(ascending=False).items()
    ]
    return {
        "rows": int(len(df)),
        "columns": int(len(df.columns)),
        "column_names": [str(column) for column in df.columns],
        "numeric_columns": [str(column) for column in numeric.columns],
        "categorical_columns": [str(column) for column in df.select_dtypes(exclude=["number"]).columns],
        "missing": missing,
        "numeric_summary": numeric_summary,
    }


def run_analysis(
    df: pd.DataFrame,
    target_column: str | None = None,
    feature_columns: list[str] | None = None,
    test_size: float = 0.25,
) -> dict[str, Any]:
    result: dict[str, Any] = {"summary": describe_dataframe(df), "prediction": None}
    target = target_column or _infer_target(df)
    if not target or target not in df.columns:
        result["message"] = "未指定可用的目標欄位；已完成描述統計，未執行模型預測。"
        return result

    feature_names = feature_columns or _default_features(df, target)
    feature_names = [column for column in feature_names if column in df.columns and column != target]
    if not feature_names:
        result["message"] = "沒有可用特徵欄位；已完成描述統計，未執行模型預測。"
        return result

    frame = df[feature_names + [target]].copy().dropna(subset=[target])
    target_values = frame[target]
    classes = list(pd.Series(target_values).drop_duplicates())
    if len(classes) != 2:
        result["message"] = "目前基線預測器只接受二元目標；已完成描述統計。"
        result["prediction"] = {"status": "SKIPPED", "reason": "target_not_binary", "target_column": target}
        return result
    if len(frame) < 12:
        result["message"] = "樣本數少於 12 筆，保留統計摘要但不訓練基線模型。"
        result["prediction"] = {"status": "SKIPPED", "reason": "too_few_rows", "target_column": target}
        return result

    y = _binary_target(target_values, classes)
    if y.sum() < 2 or (len(y) - y.sum()) < 2:
        result["message"] = "二元目標其中一類樣本不足，保留統計摘要但不訓練模型。"
        result["prediction"] = {"status": "SKIPPED", "reason": "class_too_small", "target_column": target}
        return result

    X = frame[feature_names].copy()
    numeric_features = [column for column in feature_names if pd.api.types.is_numeric_dtype(X[column])]
    categorical_features = [column for column in feature_names if column not in numeric_features]
    transformer = ColumnTransformer(
        transformers=[
            (
                "numeric",
                Pipeline([("imputer", SimpleImputer(strategy="median")), ("scale", StandardScaler())]),
                numeric_features,
            ),
            (
                "categorical",
                Pipeline(
                    [
                        ("imputer", SimpleImputer(strategy="most_frequent")),
                        ("onehot", OneHotEncoder(handle_unknown="ignore")),
                    ]
                ),
                categorical_features,
            ),
        ],
        remainder="drop",
    )
    pipeline = Pipeline(
        [
            ("features", transformer),
            ("model", LogisticRegression(max_iter=1000, class_weight="balanced", random_state=42)),
        ]
    )
    stratify = y if min(np.bincount(y)) >= 2 else None
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=min(max(test_size, 0.2), 0.4), random_state=42, stratify=stratify
    )
    pipeline.fit(X_train, y_train)
    probabilities = pipeline.predict_proba(X_test)[:, 1]
    predictions = (probabilities >= 0.5).astype(int)
    metrics: dict[str, Any] = {
        "n_train": int(len(y_train)),
        "n_test": int(len(y_test)),
        "positive_rate_test": _number(y_test.mean(), 4),
        "accuracy": _number(accuracy_score(y_test, predictions), 4),
        "balanced_accuracy": _number(balanced_accuracy_score(y_test, predictions), 4),
        "brier": _number(brier_score_loss(y_test, probabilities), 4),
        "log_loss": _number(log_loss(y_test, probabilities, labels=[0, 1]), 4),
    }
    if len(np.unique(y_test)) == 2:
        metrics["auc"] = _number(roc_auc_score(y_test, probabilities), 4)
        metrics["average_precision"] = _number(average_precision_score(y_test, probabilities), 4)
    result["prediction"] = {
        "status": "READY",
        "model_type": "logistic_regression_baseline",
        "target_column": target,
        "feature_columns": feature_names,
        "classes": [_json_value(value) for value in classes],
        "metrics": metrics,
        "preview": [
            {
                "actual": int(actual),
                "probability": _number(probability, 4),
                "prediction": int(prediction),
            }
            for actual, probability, prediction in list(zip(y_test, probabilities, predictions))[:20]
        ],
        "disclaimer": "這是上傳資料上的可重現基線，不等同工作包的正式模型發布或現場管理決策。",
    }
    result["message"] = "已完成描述統計與二元分類基線預測。"
    return result


def _infer_target(df: pd.DataFrame) -> str | None:
    for candidate in ("y", "target", "label", "outcome", "event"):
        if candidate in df.columns:
            return candidate
    return None


def _default_features(df: pd.DataFrame, target: str) -> list[str]:
    ignored = {target, "id", "index_id", "event_id", "farm_id", "pond_id", "cycle_id", "origin"}
    return [
        str(column)
        for column in df.columns
        if str(column) not in ignored
        and pd.api.types.is_numeric_dtype(df[column])
        and df[column].nunique(dropna=True) > 1
    ][:20]


def _binary_target(values: pd.Series, classes: list[Any]) -> np.ndarray:
    mapping = {classes[0]: 0, classes[1]: 1}
    return values.map(mapping).astype(int).to_numpy()


def _number(value: Any, digits: int = 6) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return round(number, digits) if np.isfinite(number) else None


def _json_value(value: Any) -> Any:
    if hasattr(value, "item"):
        return value.item()
    return value
