"""Small dense-matrix operations for the thermal control model."""

import math


def zeros(rows, columns):
    return [[0.0] * columns for _ in range(rows)]


def eye(size):
    result = zeros(size, size)
    for i in range(size):
        result[i][i] = 1.0
    return result


def transpose(a):
    return [list(row) for row in zip(*a, strict=True)]


def add(a, b):
    return [[x + y for x, y in zip(ra, rb, strict=True)]
            for ra, rb in zip(a, b, strict=True)]


def scale(a, factor):
    return [[x * factor for x in row] for row in a]


def matmul(a, b):
    columns = transpose(b)
    return [[sum(x * y for x, y in zip(row, col, strict=True))
             for col in columns] for row in a]


def norm1(a):
    return max(sum(abs(x) for x in col) for col in transpose(a))


def solve(a, b):
    """Solve A X = B with partial pivoting and singularity checks."""
    n = len(a)
    if n == 0 or any(len(row) != n for row in a) or len(b) != n:
        raise ValueError("Invalid linear-system dimensions")
    augmented = [list(row) + list(rhs) for row, rhs in zip(a, b, strict=True)]
    width = len(augmented[0])
    if any(len(row) != width for row in augmented):
        raise ValueError("Invalid right-hand-side dimensions")
    size = norm1(a)
    if not math.isfinite(size) or size == 0:
        raise ValueError("Singular or non-finite model")
    for col in range(n):
        pivot = max(range(col, n), key=lambda i: abs(augmented[i][col]))
        if abs(augmented[pivot][col]) <= 1e-14 * size:
            raise ValueError("Model is singular or ill-conditioned")
        augmented[col], augmented[pivot] = augmented[pivot], augmented[col]
        pivot_value = augmented[col][col]
        for i in range(col + 1, n):
            ratio = augmented[i][col] / pivot_value
            for j in range(col, width):
                augmented[i][j] -= ratio * augmented[col][j]
    result = zeros(n, width - n)
    for i in range(n - 1, -1, -1):
        for j in range(width - n):
            result[i][j] = (augmented[i][n+j] -
                            sum(augmented[i][k] * result[k][j]
                                for k in range(i+1, n))) / augmented[i][i]
    if not all(math.isfinite(x) for row in result for x in row):
        raise ValueError("Non-finite linear-system solution")
    return result


def exponential(matrix):
    """Matrix exponential via scaling and a convergent Taylor series."""
    n = len(matrix)
    if n == 0 or any(len(row) != n for row in matrix):
        raise ValueError("Matrix exponential requires a square matrix")
    norm = norm1(matrix)
    if not math.isfinite(norm):
        raise ValueError("Non-finite model matrix")
    scaling = max(0, math.ceil(math.log2(norm)) + 1) if norm > 0 else 0
    if scaling > 60:
        raise ValueError("Model is too stiff for reliable discretization")
    scaled = scale(matrix, 2.0 ** -scaling)
    result = eye(n)
    term = eye(n)
    for k in range(1, 101):
        term = scale(matmul(term, scaled), 1 / k)
        result = add(result, term)
        if norm1(term) <= 1e-16 * norm1(result):
            break
    else:
        raise ValueError("Matrix exponential did not converge")
    for _ in range(scaling):
        result = matmul(result, result)
    if not all(math.isfinite(x) for row in result for x in row):
        raise ValueError("Non-finite matrix exponential")
    return result
