"""Generate the projected calibration target: a 4 x 11 asymmetric circle grid.

The point order matches OpenCV's findCirclesGrid for CALIB_CB_ASYMMETRIC_GRID,
so grid_points()[i] corresponds to the i-th centre returned by detect.py.

An optional offset, in grid units, shifts the whole grid. The verify step
uses an offset of (0.5, 0.5) so the correction is scored on circles that were
not used to fit it.

Run as a script to write the pattern image:
    python -m warpei.calibration.pattern --out pattern.png
    python -m warpei.calibration.pattern --out pattern_shifted.png --offset 0.5 0.5
"""

from __future__ import annotations

import argparse

import cv2
import numpy as np

# Panel resolution in its native (portrait) orientation.
PANEL_WIDTH = 1440
PANEL_HEIGHT = 2560

# OpenCV convention: (circles per row, number of rows).
PATTERN_SIZE = (4, 11)

# Fraction of each panel dimension the grid may occupy. The footprint that is
# fitted inside this fraction is the union of the fitted grid and the shifted
# verification grid, circles included, so both always fit on the panel.
FILL_FRACTION = 0.95

# Circle radius as a fraction of the grid unit. Nearest neighbours sit
# 1.41 units apart, so 0.30 leaves a clear gap between circles.
RADIUS_FRACTION = 0.30

# Grid shift, in units, used for the held-out verification pattern.
VERIFY_OFFSET = (0.5, 0.5)


def is_landscape(width: int, height: int) -> bool:
    """A landscape panel gets the grid turned 90 degrees so it fills the width."""
    return width > height


def _span_units(pattern_size: tuple[int, int], landscape: bool) -> tuple[float, float]:
    """Grid extent in units along panel x and y, centre to centre."""
    cols, rows = pattern_size
    across = 2 * (cols - 1) + 1   # the staggered direction, including the stagger
    down = rows - 1
    return (down, across) if landscape else (across, down)


def grid_unit(width: int = PANEL_WIDTH, height: int = PANEL_HEIGHT,
              pattern_size: tuple[int, int] = PATTERN_SIZE,
              fill: float = FILL_FRACTION) -> float:
    """Return the grid unit in panel pixels.

    In an asymmetric grid, circles in a row are 2 units apart, odd rows are
    shifted by 1 unit, and rows are 1 unit apart. The unit is chosen so that
    the fitted grid and the verification grid (shifted by VERIFY_OFFSET),
    with their circles, together occupy at most `fill` of each dimension.
    """
    span_x, span_y = _span_units(pattern_size, is_landscape(width, height))
    extra = 2 * RADIUS_FRACTION
    need_x = span_x + abs(VERIFY_OFFSET[0]) + extra
    need_y = span_y + abs(VERIFY_OFFSET[1]) + extra
    return min(fill * width / need_x, fill * height / need_y)


def grid_points(width: int = PANEL_WIDTH, height: int = PANEL_HEIGHT,
                pattern_size: tuple[int, int] = PATTERN_SIZE,
                fill: float = FILL_FRACTION,
                offset: tuple[float, float] = (0.0, 0.0)) -> np.ndarray:
    """Return the circle centres in panel pixels, shape (N, 2), float32.

    Order: row by row, left to right, same as findCirclesGrid.
    offset shifts every centre by (dx, dy) grid units. The union of the
    unshifted grid and the VERIFY_OFFSET grid is centred on the panel.

    On a landscape panel the grid is turned 90 degrees (rows run along x).
    findCirclesGrid then reports the rows in the opposite order, so row 0 is
    placed at the right-hand edge to keep grid_points()[i] matched to the
    i-th detected centre.
    """
    cols, rows = pattern_size
    landscape = is_landscape(width, height)
    unit = grid_unit(width, height, pattern_size, fill)
    span_x, span_y = _span_units(pattern_size, landscape)
    x0 = (width - (span_x + VERIFY_OFFSET[0]) * unit) / 2.0 + offset[0] * unit
    y0 = (height - (span_y + VERIFY_OFFSET[1]) * unit) / 2.0 + offset[1] * unit

    points = []
    for row in range(rows):
        for col in range(cols):
            along = (2 * col + row % 2) * unit      # staggered direction
            if landscape:
                x = x0 + (rows - 1 - row) * unit
                y = y0 + along
            else:
                x = x0 + along
                y = y0 + row * unit
            points.append((x, y))
    return np.array(points, dtype=np.float32)


def circle_radius(width: int = PANEL_WIDTH, height: int = PANEL_HEIGHT,
                  pattern_size: tuple[int, int] = PATTERN_SIZE,
                  fill: float = FILL_FRACTION) -> int:
    """Return the circle radius in panel pixels."""
    return int(round(RADIUS_FRACTION * grid_unit(width, height, pattern_size, fill)))


def render_pattern(width: int = PANEL_WIDTH, height: int = PANEL_HEIGHT,
                   pattern_size: tuple[int, int] = PATTERN_SIZE,
                   fill: float = FILL_FRACTION,
                   dark_on_light: bool = True,
                   offset: tuple[float, float] = (0.0, 0.0)) -> np.ndarray:
    """Draw the pattern as an 8-bit grayscale image of shape (height, width).

    dark_on_light=True draws black circles on a white field, which is what
    OpenCV's default blob detector looks for.
    """
    background, foreground = (255, 0) if dark_on_light else (0, 255)
    image = np.full((height, width), background, dtype=np.uint8)
    radius = circle_radius(width, height, pattern_size, fill)
    for x, y in grid_points(width, height, pattern_size, fill, offset):
        if not (radius <= x < width - radius and radius <= y < height - radius):
            raise ValueError(f"offset {offset} pushes a circle off the panel")
        cv2.circle(image, (int(round(x)), int(round(y))), radius,
                   foreground, thickness=-1, lineType=cv2.LINE_AA)
    return image


def main() -> None:
    parser = argparse.ArgumentParser(description="Write the calibration pattern image.")
    parser.add_argument("--out", default="pattern.png")
    parser.add_argument("--width", type=int, default=PANEL_WIDTH)
    parser.add_argument("--height", type=int, default=PANEL_HEIGHT)
    parser.add_argument("--offset", type=float, nargs=2, default=(0.0, 0.0),
                        metavar=("DX", "DY"), help="shift the grid by DX DY grid units")
    parser.add_argument("--light-on-dark", action="store_true",
                        help="white circles on black instead of black on white")
    args = parser.parse_args()

    offset = (args.offset[0], args.offset[1])
    image = render_pattern(args.width, args.height,
                           dark_on_light=not args.light_on_dark, offset=offset)
    cv2.imwrite(args.out, image)
    print(f"Wrote {args.out}: {args.width}x{args.height}, "
          f"{len(grid_points(args.width, args.height))} circles, "
          f"radius {circle_radius(args.width, args.height)} px, offset {offset}")


if __name__ == "__main__":
    main()
