"""Exact-product real-model bounds and capped deployed-score enumeration."""

import ctypes
import hashlib
import platform
import sys
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache
from itertools import product
from math import inf, isfinite, nextafter
from pathlib import Path
from threading import RLock

import numpy as np
import scipy.sparse._sparsetools as sparse_kernel
import scipy.special._special_ufuncs as sigmoid_provider
import scipy.special._ufuncs as sigmoid_exports
import sklearn.linear_model._base as linear_runtime
import sklearn.linear_model._logistic as logistic_runtime
import sklearn.preprocessing._data as scaler_runtime
import sklearn.utils.sparsefuncs as sparse_scaling
from numpy._core import _multiarray_umath as numpy_kernel
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_info, threadpool_limits

from logintel.features.extraction import MAX_EXACT_COUNT, CSRBuilder, SparseRow
from logintel.features.schema import json_identity
from logintel.model_bundle import ModelBundle, linear_parameters, runtime_versions
from logintel.training.estimators import LogisticAnomaly

from .limits import DIMENSION, EvidenceError

_NUMERIC_LOCK = RLock()
NUMERIC_EVALUATOR = "canonical-single-csr/2"


@lru_cache(maxsize=1)
def _build_identity() -> dict:
    modules = (numpy_kernel, sparse_kernel, sigmoid_exports, sigmoid_provider, logistic_runtime,
               linear_runtime, scaler_runtime, sparse_scaling)
    files = {}
    for module in modules:
        filename = getattr(module, "__file__", None)
        if not filename:
            raise EvidenceError("unsupported_input", f"Cannot locate numerical implementation {module.__name__}")
        files[module.__name__] = Path(filename)
    files["python_executable"] = Path(sys.executable)
    if sys.platform == "win32":
        dll = f"python{sys.version_info.major}{sys.version_info.minor}.dll"
        runtime = next((path for root in (sys.base_prefix, sys.base_exec_prefix)
                        if (path := Path(root) / dll).is_file()), None)
        if runtime is None:
            raise EvidenceError("unsupported_input", "Cannot identify the running Python DLL")
        files["python_dll"] = runtime
    return {
        "versions": runtime_versions(), "python_build": sys.version,
        "platform": platform.platform(), "machine": platform.machine(), "processor": platform.processor(),
        "cpu_features": sorted(name for name, enabled in numpy_kernel.__cpu_features__.items() if enabled),
        "implementation": {name: _binary_hash(path) for name, path in files.items()},
    }


def _check_rounding() -> None:
    try:
        if sys.platform == "win32":
            control = ctypes.CDLL("ucrtbase")._controlfp
            control.argtypes = (ctypes.c_uint, ctypes.c_uint)
            control.restype = ctypes.c_uint
            is_nearest = not control(0, 0) & 0x300
        else:
            is_nearest = ctypes.CDLL(None).fegetround() == 0
    except (AttributeError, OSError) as error:
        raise EvidenceError("unsupported_input", "Cannot establish the floating-point rounding mode") from error
    half = 2.0**-53
    half32 = np.float32(2.0**-24)
    one32 = np.float32(1)
    if (not is_nearest or float(1 + half) != 1 or float(-1 - half) != -1
            or one32 + half32 != one32 or -one32 - half32 != -one32
            or np.float32(2.0**-126) * np.float32(0.5) != np.float32(2.0**-127)
            or np.float32(2.0**-127) * np.float32(2.0) != np.float32(2.0**-126)):
        raise EvidenceError("unsupported_input", "Requires nearest-even and gradual underflow")


@contextmanager
def numeric_profile(bundle: ModelBundle) -> Iterator[dict]:
    if (sys.implementation.name != "cpython" or sys.platform not in ("win32", "linux")
            or platform.machine().lower() not in ("amd64", "x86_64")
            or (sys.float_info.radix, sys.float_info.mant_dig) != (2, 53)
            or bundle.identity.get("runtime") != runtime_versions()):
        raise EvidenceError("unsupported_input", "Unsupported numerical runtime or backend")
    with _NUMERIC_LOCK, threadpool_limits(limits=1):
        _check_rounding()
        # Binary LogisticRegression.predict_proba delegates to LinearClassifierMixin._predict_proba_lr.
        if not isinstance(linear_runtime.expit, np.ufunc) or linear_runtime.expit is not sigmoid_provider.expit:
            raise EvidenceError("unsupported_input", "Unsupported sigmoid provider for the fitted scorer")
        build = _build_identity()
        pools = threadpool_info()
        if any(pool["num_threads"] != 1 for pool in pools):
            raise EvidenceError("unsupported_input", "Cannot enforce single-threaded numerical execution")
        libraries = []
        for pool in pools:
            library = {name: pool.get(name) for name in
                       ("internal_api", "version", "threading_layer", "architecture", "num_threads")}
            path = Path(pool["filepath"])
            library["binary"] = _binary_hash(path)
            libraries.append(library)
        runtime_id = json_identity({**build, "libraries": sorted(libraries, key=json_identity)})
        yield {"evaluator": NUMERIC_EVALUATOR, "runtime_id": runtime_id,
               "arithmetic": "f32-transform/f64-scorer", "rounding": "nearest-even"}
        _check_rounding()


@lru_cache(maxsize=16)
def _binary_hash(path: Path) -> str:
    try:
        with path.open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest()
    except OSError as error:
        raise EvidenceError("unsupported_input", "Cannot read an implementation artifact for the numerical profile") from error


def validate_counts(counts: Sequence[int], dimension: int = DIMENSION) -> None:
    if (len(counts) != dimension or any(type(count) is not int or not 0 <= count <= MAX_EXACT_COUNT
                                        for count in counts) or sum(counts) > MAX_EXACT_COUNT):
        raise ValueError("Invalid exact float32 count vector")


def count_row(counts: Sequence[int]):
    """Internal Set A row, including an empty row for the deletion experiment."""
    validate_counts(counts)
    columns = [index for index, count in enumerate(counts) if count]
    builder = CSRBuilder(DIMENSION)
    builder.append(SparseRow(columns, [counts[index] for index in columns], 0, ()))
    return builder.matrix()


def completion_count(lower: Sequence[int], ceiling: Sequence[int], cap: int) -> int:
    validate_counts(lower)
    validate_counts(ceiling)
    if any(x > n for x, n in zip(lower, ceiling, strict=True)):
        raise ValueError("Verified counts exceed the full session")
    size = 1
    for x, n in zip(lower, ceiling, strict=True):
        width = n - x + 1
        if size > cap // width:
            return cap + 1
        size *= width
    return size


def outward(value: Fraction, direction: float) -> float:
    rounded = float(value)
    exact = Fraction.from_float(rounded)
    if (direction < 0 and exact > value) or (direction > 0 and exact < value):
        rounded = nextafter(rounded, direction)
    if not isfinite(rounded):
        raise ValueError("Real logit endpoint is nonfinite")
    return rounded


@dataclass(frozen=True, slots=True)
class Proof:
    minimum: float
    maximum: float
    completions: int

    def agrees(self, threshold: float, anomalous: bool) -> bool:
        return self.minimum >= threshold if anomalous else self.maximum < threshold


class CountScorer:
    """One verified model and ceiling, with a shared score-call allowance."""

    def __init__(self, bundle: ModelBundle, ceiling: tuple[int, ...], rows: int):
        self.bundle = bundle
        self.ceiling = ceiling
        self.limit = rows
        self.rows = 0
        self.transform_rows = 0
        self.model = bundle._model
        if (type(self.model) is not LogisticAnomaly or bundle.schema.configuration != "A"
                or bundle.schema.dimension != DIMENSION or not 0 < bundle.threshold < 1
                or tuple(self.model.pipeline.named_steps) != ("scale", "classifier")):
            raise EvidenceError("unsupported_input", "Unsupported fitted model or threshold")
        self.scaler = self.model.pipeline["scale"]
        classifier = self.model.pipeline["classifier"]
        if (type(self.scaler) is not StandardScaler or type(classifier) is not LogisticRegression
                or not self.scaler.copy or any(array.dtype != np.float64 for array in
                                              (self.scaler.scale_, classifier.coef_, classifier.intercept_))):
            raise EvidenceError("unsupported_input", "Unsupported scaler or coefficient precision")
        parameters = linear_parameters(self.model, self.bundle.schema)
        self.weights = tuple(Fraction.from_float(value) for value in parameters["coefficients"])
        self.intercept = Fraction.from_float(parameters["intercept"])
        self.high = self.contributions(ceiling)
        # A deliberately loose overflow guard. Every transformed count is bounded by its
        # ceiling endpoint. The factor of two leaves ample headroom for 85 rounded sums.
        if abs(self.intercept) + sum(map(abs, self.high)) > Fraction.from_float(sys.float_info.max) / 2:
            raise EvidenceError("unsupported_input", "Deployed intermediate logits may overflow")

    def contributions(self, counts: Sequence[int]) -> tuple[Fraction, ...]:
        self.transform_rows += 1
        try:
            with np.errstate(over="raise", invalid="raise", divide="raise"):
                transformed = self.scaler.transform(count_row(counts))
        except FloatingPointError as error:
            raise EvidenceError("unsupported_input", "Nonfinite fitted scaler transform") from error
        if transformed.dtype != np.float32 or not np.all(np.isfinite(transformed.data) & (transformed.data >= 0)):
            raise EvidenceError("unsupported_input", "Unsupported fitted scaler output")
        terms = [Fraction(0)] * DIMENSION
        for index, value in zip(transformed.indices, transformed.data, strict=True):
            terms[index] = self.weights[index] * Fraction.from_float(float(value))
        return tuple(terms)

    def full_attribution(self) -> dict | None:
        """Describe the original row using the already reconciled fitted products."""
        exact = self.intercept + sum(self.high)
        try:
            deployed = float(self.model.pipeline.decision_function(count_row(self.ceiling))[0])
        except (ValueError, FloatingPointError):
            return None
        if not isfinite(deployed):
            return None
        difference = abs(Fraction.from_float(deployed) - exact)
        return {
            "terms": [(count, float(delta).hex()) for count, delta in zip(self.ceiling, self.high, strict=True)],
            "intercept": float(self.intercept).hex(), "reconstructed_logit": float(exact).hex(),
            "deployed_logit": deployed.hex(), "absolute_logit_difference": float(difference).hex(),
            "exact_logit_parity": difference == 0,
        }

    def real_bounds(self, lower: Sequence[int]) -> tuple[Fraction, Fraction]:
        completion_count(lower, self.ceiling, 0)
        low = self.contributions(lower)
        return (self.intercept + sum(map(min, low, self.high)),
                self.intercept + sum(map(max, low, self.high)))

    def outward_bounds(self, lower: Sequence[int]) -> list[str]:
        low, high = self.real_bounds(lower)
        return [outward(low, -inf).hex(), outward(high, inf).hex()]

    def score(self, counts: Sequence[int]) -> float:
        if self.rows >= self.limit:
            raise EvidenceError("budget_exhausted", "Numerical score-row limit")
        row = count_row(counts)
        self.rows += 1
        try:
            score = float(self.model.score_anomaly(row)[0])
        except (ValueError, FloatingPointError) as error:
            raise EvidenceError("unsupported_input", "The fitted scorer rejected a canonical completion") from error
        if not 0.0 <= score <= 1.0:
            raise EvidenceError("unsupported_input", "Nonfinite or out-of-range deployed score")
        return score

    def prove(self, lower: Sequence[int], cap: int, *, reserve: int = 0) -> Proof | None:
        cap = max(0, min(cap, self.limit - self.rows - reserve))
        size = completion_count(lower, self.ceiling, cap)
        if size > cap:
            return None
        minimum, maximum = inf, -inf
        widths = [range(x, n + 1) for x, n in zip(lower, self.ceiling, strict=True)]
        for counts in product(*widths):
            score = self.score(counts)
            minimum, maximum = min(minimum, score), max(maximum, score)
        return Proof(minimum, maximum, size)
