"""Compare bounded curves using actual point membership, not equal CAD parameters."""
from math import dist, isfinite


def compare(length, source, projected_length, projection, middle_gap, tolerance):
    if (len(source) != 9 or len(projection) != 9
            or not all(isfinite(x) for x in (length, projected_length, *source, *projection, middle_gap, tolerance))
            or min(length, projected_length) <= tolerance or middle_gap < 0 or tolerance <= 0):
        raise ValueError("Invalid projection evidence")
    forward = max(dist(source[:3], projection[:3]), dist(source[6:], projection[6:]))
    reverse = max(dist(source[:3], projection[6:]), dist(source[6:], projection[:3]))
    error = max(abs(length-projected_length), min(forward, reverse), middle_gap)
    return dict(error_mm=error, endpoint_error_mm=min(forward, reverse),
                sample_shift_mm=dist(source[3:6], projection[3:6]), middle_gap_mm=middle_gap,
                length_error_mm=abs(length-projected_length), passed=error <= tolerance)
