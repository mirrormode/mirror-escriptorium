def remove_duplicate_points(baseline):
    """
    Collapse consecutive identical points of a baseline into a single one.

    Kraken cannot extract a line whose baseline has a segment without a
    length, so its transcription would be empty. A baseline which consists
    of a single repeated point is returned unchanged, because a baseline
    needs at least two points.
    """
    if not baseline:
        return baseline
    points = [point for i, point in enumerate(baseline)
              if i == 0 or tuple(point) != tuple(baseline[i - 1])]
    return points if len(points) > 1 else baseline
