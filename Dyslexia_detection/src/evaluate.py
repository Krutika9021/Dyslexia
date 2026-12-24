"""Evaluate the screening model on REAL student data (holdout + grouped CV).

Builds labelled rows from Dyslexia_detection/data/sessions/*.json (same weak
labels as build_training_dataset.py) and re-fits the same pipeline
(train_model.build_pipeline) on those rows. Does not use
synthetic_eye_dyslexia_dataset.csv — that is the training source for the
deployed screening model, and using it here would double-count it.
"""

from __future__ import annotations

import json
import os
import sys
from collections import Counter

import numpy as np
import pandas as pd
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
)
from sklearn.model_selection import (
    GroupKFold,
    KFold,
    StratifiedGroupKFold,
    StratifiedKFold,
    train_test_split,
)
from sklearn.utils.class_weight import compute_sample_weight

from train_model import MODEL_FEATURES, build_pipeline

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
# The deployed model is trained on the synthetic dataset's target column
# ("dyslexia"). Real-student rows carry the weak behavioral label under
# their own column name, which is what evaluate.py scores:
EVAL_TARGET_COL = "presence_of_dyslexia"
SESSIONS_DIR = os.path.join(BASE_DIR, "../data/sessions")
CSV_PATH = os.path.join(BASE_DIR, "../data/training_from_sessions.csv")
RANDOM_STATE = 42
N_SPLITS = 5
TEST_SIZE = 0.25
POS_LABEL = 1


def session_to_row(session: dict, source_file: str) -> dict | None:
    errors_count = len(session.get("errors", []))
    total_q = len(session.get("task_timestamps", [])) // 2
    accuracy = (total_q - errors_count) / total_q if total_q > 0 else None
    reading_speed = session.get("reading_speed_wpm")
    if accuracy is None or reading_speed is None:
        return None

    # Same weak label as build_training_dataset.py (not a clinical diagnosis).
    presence_of_dyslexia = int(accuracy < 0.6 and reading_speed < 100)

    fixation_stats = session.get("fixation_stats", {}) or {}
    saccade_stats = session.get("saccade_stats", {}) or {}
    regressions = session.get("regressions", {}) or {}
    calibration_data = session.get("calibration_data", {}) or {}
    device_meta = session.get("device_metadata", {}) or {}
    name = session.get("name") or session.get("user_id") or "unknown"

    return {
        "participant_id": str(name).strip() or "unknown",
        "source_file": source_file,
        "age": int(session["age"]),
        "grade": int(session["grade"]),
        "language": session.get("language", "en"),
        "device_type": device_meta.get("device_type", "Desktop"),
        "family_history": int(session.get("family_history", 0)),
        "calibration_quality": float(calibration_data.get("calibration_quality", 0.9)),
        "errors_count": errors_count,
        "fixation_mean_dur": fixation_stats.get("mean_duration", 0.0),
        "fixation_count": fixation_stats.get("count", 0),
        "saccade_mean_amp": saccade_stats.get("mean_amplitude", 0.0),
        "regressions_count": regressions.get("count", 0),
        "scanpath_entropy": session.get("scanpath_entropy", 0.0),
        "reading_speed": float(reading_speed),
        "total_reading_time": float(session.get("total_reading_time_ms", 0)) / 1000.0,
        EVAL_TARGET_COL: presence_of_dyslexia,
    }


def load_labelled_dataset() -> pd.DataFrame:
    rows = []
    skipped = 0
    if os.path.isdir(SESSIONS_DIR):
        for filename in sorted(os.listdir(SESSIONS_DIR)):
            if not filename.endswith(".json"):
                continue
            path = os.path.join(SESSIONS_DIR, filename)
            try:
                with open(path, "r", encoding="utf-8") as handle:
                    session = json.load(handle)
                row = session_to_row(session, filename)
                if row is None:
                    skipped += 1
                    continue
                rows.append(row)
            except Exception as exc:
                skipped += 1
                print(f"Skipping {filename}: {exc}")

    if rows:
        df = pd.DataFrame(rows)
        print(f"Loaded labelled rows from session JSON files: {len(df)}")
        print(f"Sessions skipped (missing accuracy/reading speed or parse error): {skipped}")
        return df

    if not os.path.exists(CSV_PATH):
        return pd.DataFrame()

    print(
        "No labelled session JSON rows found; falling back to "
        f"{os.path.abspath(CSV_PATH)}"
    )
    df = pd.read_csv(CSV_PATH)
    if "participant_id" not in df.columns:
        df["participant_id"] = np.arange(len(df)).astype(str)
    return df


def print_dataset_summary(df: pd.DataFrame) -> None:
    y = df[EVAL_TARGET_COL].astype(int)
    counts = y.value_counts().sort_index()
    print()
    print("=" * 60)
    print(" DATASET")
    print("=" * 60)
    print(f"  Source: real session files under data/sessions")
    print(f"  Label:  {EVAL_TARGET_COL} (weak rule: accuracy < 0.6 AND reading_speed_wpm < 100)")
    print(f"  Rows:   {len(df)}")
    print("  Class balance:")
    for label, count in counts.items():
        pct = 100.0 * count / len(df)
        print(f"    class {int(label)}: {int(count)} ({pct:.1f}%)")
    n_people = df["participant_id"].nunique()
    print(f"  Participants (name/user_id groups): {n_people}")
    people = Counter(df["participant_id"].tolist())
    multi = {k: v for k, v in people.items() if v > 1}
    if multi:
        print("  People with more than one labelled row:")
        for name, n in sorted(multi.items(), key=lambda kv: (-kv[1], kv[0])):
            print(f"    {name}: {n}")
    print("=" * 60)


def metric_dict(y_true, y_pred) -> dict:
    y_true = np.asarray(y_true)
    y_pred = np.asarray(y_pred)
    labels = [0, 1]
    return {
        "accuracy": float(accuracy_score(y_true, y_pred)),
        "precision": float(
            precision_score(y_true, y_pred, pos_label=POS_LABEL, zero_division=0)
        ),
        "recall": float(
            recall_score(y_true, y_pred, pos_label=POS_LABEL, zero_division=0)
        ),
        "f1": float(f1_score(y_true, y_pred, pos_label=POS_LABEL, zero_division=0)),
        "confusion_matrix": confusion_matrix(y_true, y_pred, labels=labels),
    }


def print_metrics(title: str, metrics: dict) -> None:
    cm = metrics["confusion_matrix"]
    print(title)
    print(f"  Accuracy:  {metrics['accuracy']:.4f}")
    print(f"  Precision: {metrics['precision']:.4f}  (positive class={POS_LABEL})")
    print(f"  Recall:    {metrics['recall']:.4f}  (positive class={POS_LABEL})")
    print(f"  F1:        {metrics['f1']:.4f}  (positive class={POS_LABEL})")
    print("  Confusion matrix [true\\pred] labels [0, 1]:")
    print(f"    {cm[0].tolist()}")
    print(f"    {cm[1].tolist()}")
    tn, fp, fn, tp = cm.ravel()
    print(f"    tn={tn}  fp={fp}  fn={fn}  tp={tp}")


def fit_predict(X_train, y_train, X_test):
    pipeline = build_pipeline()
    sample_weight = compute_sample_weight(class_weight="balanced", y=y_train)
    pipeline.fit(X_train, y_train, gb__sample_weight=sample_weight)
    return pipeline.predict(X_test)


def majority_predict(y_train, n_test: int):
    values, counts = np.unique(np.asarray(y_train), return_counts=True)
    majority = int(values[np.argmax(counts)])
    return np.full(n_test, majority, dtype=int)


def choose_cv(y: pd.Series, groups: pd.Series):
    n = len(y)
    n_groups = groups.nunique()
    min_class = int(y.value_counts().min()) if len(y) else 0
    n_classes = int(y.nunique())

    print()
    print("=" * 60)
    print(" SPLIT STRATEGY")
    print("=" * 60)

    if n < 2:
        print("  Too few rows for any split.")
        return None, None

    use_groups = n_groups >= 2 and n_groups < n
    if n_groups == n:
        print("  One labelled row per participant; grouping is equivalent to row-level splits.")
        use_groups = True

    cv = None
    holdout_ok_stratify = n_classes > 1 and min_class >= 2
    cv_ok_stratify = n_classes > 1 and min_class >= N_SPLITS

    if use_groups and cv_ok_stratify and n_groups >= N_SPLITS:
        cv = StratifiedGroupKFold(n_splits=N_SPLITS, shuffle=True, random_state=RANDOM_STATE)
        print(f"  CV: StratifiedGroupKFold(n_splits={N_SPLITS}) grouped by participant_id")
    elif use_groups and n_groups >= N_SPLITS:
        cv = GroupKFold(n_splits=N_SPLITS)
        print(f"  CV: GroupKFold(n_splits={N_SPLITS}) grouped by participant_id")
        print(
            f"  Stratified CV not possible: minority class count={min_class} "
            f"< n_splits={N_SPLITS}"
        )
    elif cv_ok_stratify:
        cv = StratifiedKFold(n_splits=N_SPLITS, shuffle=True, random_state=RANDOM_STATE)
        print(f"  CV: StratifiedKFold(n_splits={N_SPLITS}) (no usable grouping)")
    elif n >= N_SPLITS:
        cv = KFold(n_splits=N_SPLITS, shuffle=True, random_state=RANDOM_STATE)
        print(f"  CV: KFold(n_splits={N_SPLITS}) (unstratified)")
        print(
            f"  Stratified CV not possible: minority class count={min_class} "
            f"< n_splits={N_SPLITS}"
        )
    else:
        print(f"  Cannot run {N_SPLITS}-fold CV: n_rows={n}")

    print(
        f"  Holdout stratified={holdout_ok_stratify} "
        f"(test_size={TEST_SIZE}, min_class={min_class})"
    )
    print("=" * 60)
    return cv, holdout_ok_stratify


def run_holdout(X, y, groups, stratify: bool) -> None:
    print()
    print("=" * 60)
    print(" HOLDOUT TRAIN/TEST")
    print("=" * 60)
    split_kwargs = {
        "test_size": TEST_SIZE,
        "random_state": RANDOM_STATE,
    }
    try:
        if stratify:
            X_train, X_test, y_train, y_test, g_train, g_test = train_test_split(
                X, y, groups, stratify=y, **split_kwargs
            )
            print("  Split: stratified on label")
        else:
            X_train, X_test, y_train, y_test, g_train, g_test = train_test_split(
                X, y, groups, **split_kwargs
            )
            print("  Split: random (not stratified; too few minority-class rows)")
    except ValueError as exc:
        print(f"  Holdout split failed: {exc}")
        return

    overlap = set(g_train.unique()) & set(g_test.unique())
    print(f"  Train rows={len(y_train)}  Test rows={len(y_test)}")
    print(f"  Train class counts: {y_train.value_counts().to_dict()}")
    print(f"  Test class counts:  {y_test.value_counts().to_dict()}")
    print(f"  Participants overlapping train/test: {sorted(overlap) if overlap else 'none'}")

    y_pred = fit_predict(X_train, y_train, X_test)
    y_base = majority_predict(y_train, len(y_test))
    print()
    print_metrics("  Model", metric_dict(y_test, y_pred))
    print()
    print_metrics("  Majority-class baseline (from train labels only)", metric_dict(y_test, y_base))


def run_cv(cv, X, y, groups) -> None:
    print()
    print("=" * 60)
    print(f" {N_SPLITS}-FOLD CROSS-VALIDATION")
    print("=" * 60)
    if cv is None:
        print("  Skipped.")
        return

    fold_metrics = []
    fold_base = []
    oof_true = []
    oof_pred = []
    oof_base = []

    split_args = (X, y, groups) if "Group" in cv.__class__.__name__ else (X, y)
    for fold, (train_idx, test_idx) in enumerate(cv.split(*split_args), start=1):
        X_train, X_test = X.iloc[train_idx], X.iloc[test_idx]
        y_train, y_test = y.iloc[train_idx], y.iloc[test_idx]
        y_pred = fit_predict(X_train, y_train, X_test)
        y_base = majority_predict(y_train, len(y_test))
        m = metric_dict(y_test, y_pred)
        b = metric_dict(y_test, y_base)
        fold_metrics.append(m)
        fold_base.append(b)
        oof_true.extend(y_test.tolist())
        oof_pred.extend(y_pred.tolist())
        oof_base.extend(y_base.tolist())
        print(
            f"  Fold {fold}: n_test={len(y_test)} "
            f"test_classes={y_test.value_counts().to_dict()} "
            f"acc={m['accuracy']:.4f} prec={m['precision']:.4f} "
            f"rec={m['recall']:.4f} f1={m['f1']:.4f}"
        )

    def summarize(name: str, items: list[dict]) -> None:
        print(f"\n  {name} mean ± std over folds:")
        for key in ("accuracy", "precision", "recall", "f1"):
            vals = np.array([item[key] for item in items], dtype=float)
            print(f"    {key:10s} {vals.mean():.4f} ± {vals.std(ddof=0):.4f}")

    summarize("Model", fold_metrics)
    summarize("Majority-class baseline", fold_base)

    print()
    print_metrics("  Model pooled out-of-fold", metric_dict(oof_true, oof_pred))
    print()
    print_metrics(
        "  Majority-class baseline pooled out-of-fold",
        metric_dict(oof_true, oof_base),
    )


def main() -> int:
    df = load_labelled_dataset()
    if df.empty or EVAL_TARGET_COL not in df.columns:
        print("No labelled dataset found in the repo. Stopping.")
        return 1

    missing = [col for col in MODEL_FEATURES + [EVAL_TARGET_COL] if col not in df.columns]
    if missing:
        print(f"Labelled data is missing required columns: {missing}")
        return 1

    print_dataset_summary(df)
    X = df[MODEL_FEATURES].copy()
    y = df[EVAL_TARGET_COL].astype(int)
    groups = df["participant_id"]

    if y.nunique() < 1:
        print("No labels present. Stopping.")
        return 1

    cv, holdout_stratify = choose_cv(y, groups)
    run_holdout(X, y, groups, holdout_stratify)
    run_cv(cv, X, y, groups)

    print()
    print("Limitations:")
    print("  - Labels are a weak behavioral rule, not clinician-confirmed diagnoses.")
    print("  - The positive class is defined using accuracy and reading speed;")
    print("    reading speed IS a model feature (accuracy and errors_count are not),")
    print("    so real-student numbers above are an upper bound, not clinical accuracy.")
    print("  - Smoke Test rows are automated sessions, not independent people.")
    print("  - synthetic_eye_dyslexia_dataset.csv was not used.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
