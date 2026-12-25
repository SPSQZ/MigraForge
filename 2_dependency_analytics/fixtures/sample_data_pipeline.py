"""Sample Python module for standalone Member 2 analysis and demo."""

import json
from statistics import mean

import numpy as np
import pandas as pd


def summarize_transactions(csv_path: str) -> str:
    df = pd.read_csv(csv_path)
    df = df.dropna(subset=["amount"])
    grouped = df.groupby("category")["amount"].agg(["sum", "mean"]).reset_index()

    values = np.array(grouped["sum"].to_list(), dtype=float)
    std_val = float(np.std(values)) if len(values) > 0 else 0.0
    avg_val = mean(values.tolist()) if len(values) > 0 else 0.0

    result = {
        "rows": int(len(df)),
        "avg_category_total": round(avg_val, 2),
        "std_category_total": round(std_val, 2),
        "categories": grouped.to_dict(orient="records"),
    }
    return json.dumps(result)
