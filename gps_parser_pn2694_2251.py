#!/usr/bin/env python3
"""
gps_parser.py
Parses mixed GPS text files (NMEA + custom lines) passed on the command line
but located inside the folder FILES_FOR_FALL_2025_PROJECT.

Usage:
    python gps_parser.py file1.txt file2.txt ...
"""

import sys
import os
import pynmea2
from shapely.geometry import MultiPoint
import simplekml
import math
import re

FOLDER = "FILES_FOR_FALL_2025_PROJECT"
OUTPUT_FILE = "gps_results_pn2694.kml"

'''
- Reads one GPS text file line by line.
- Supports two different formats:
  1. Custom text lines that look like:
       lng=-77.437911, lat=43.138591, altitude=141.30,
  2. Standard NMEA sentences like:
       $GPGGA,143745.000,4308.3155,N,07726.2748,W
       $GPRMC,143744.750,A,4308.3155,N,07726.2747,W
- Uses regex to extract numbers from custom lines.
- Uses pynmea2 to parse NMEA sentences safely.
- Collects points into a list of dictionaries:
       { 'lat': ..., 'lon': ..., 'alt': ... }
- Returns the full list of parsed GPS points.
'''
def parse_gps_file(path):
    points = []
    with open(path, 'r', errors='ignore') as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue

            lat, lon, alt = None, None, None

            # --- Case 1: Custom "lng=..., lat=..., altitude=..." lines ---
            if "lng=" in line and "lat=" in line:
                try:
                    lon_match = re.search(r"lng=(-?\d+\.\d+)", line)
                    lat_match = re.search(r"lat=(-?\d+\.\d+)", line)
                    alt_match = re.search(r"altitude=(-?\d+\.\d+)", line)
                    if lon_match and lat_match:
                        lon = float(lon_match.group(1))
                        lat = float(lat_match.group(1))
                        if alt_match:
                            alt = float(alt_match.group(1))
                except Exception:
                    pass

            # --- Case 2: NMEA sentences like $GPGGA or $GPRMC ---
            elif line.startswith("$"):
                try:
                    msg = pynmea2.parse(line, check=False)
                    if hasattr(msg, 'latitude') and hasattr(msg, 'longitude'):
                        lat = float(msg.latitude)
                        lon = float(msg.longitude)
                    if hasattr(msg, 'altitude'):
                        try:
                            alt = float(msg.altitude)
                        except Exception:
                            pass
                except Exception:
                    continue

            # If we managed to parse lat/lon, add the point
            if lat is not None and lon is not None:
                points.append({'lat': lat, 'lon': lon, 'alt': alt})

    return points


'''
- Checks whether a given point is a "local peak" in the altitude sequence.
- A local peak = altitude higher than both neighbors (left and right).
- `min_prominence` sets the minimum difference to neighbors to count as a peak.
- Returns True if it's a peak, False otherwise.
'''
def local_peaks(alts, idx, min_prominence=0.5):
    if idx <= 0 or idx >= len(alts) - 1:
        return False
    a = alts[idx]
    if a is None:
        return False
    left = alts[idx - 1] if alts[idx - 1] is not None else -1e12
    right = alts[idx + 1] if alts[idx + 1] is not None else -1e12
    return a > left and a > right and (a - max(left, right) >= min_prominence)


'''
- Builds a KML file using simplekml.
- all_paths = list of (filename, [points]) pairs.
- output_path = filename for the KML output.
- hull_polygon = convex hull (shapely polygon) of ALL GPS points combined.
- Defines required styles like coloring path cyan and making the convex hull white
- Draws path for the points and also highlights the lcoal peaks with marker
- Draws convex hull
  4. Saves KML to disk.

'''
def build_kml(all_paths, output_path, hull_polygon=None):
    kml = simplekml.Kml()

    # --- Style definitions ---
    line_style = simplekml.Style()
    line_style.linestyle.width = 3
    line_style.linestyle.color = simplekml.Color.cyan

    peak_style = simplekml.Style()
    peak_style.iconstyle.icon.href = 'http://maps.google.com/mapfiles/kml/pushpin/ylw-pushpin.png'
    peak_style.iconstyle.scale = 1.0

    hull_style = simplekml.Style()
    hull_style.polystyle.fill = 0  # outline only, transparent inside
    hull_style.linestyle.width = 3
    hull_style.linestyle.color = simplekml.Color.white

    # --- Add paths from each file ---
    for fname, pts in all_paths:
        if not pts:
            continue
        coords = [(p['lon'], p['lat'], p['alt'] if p['alt'] else 0) for p in pts]
        ls = kml.newlinestring(name=os.path.basename(fname))
        ls.coords = coords
        ls.style = line_style
        ls.altitudemode = simplekml.AltitudeMode.clamptoground

        # --- Add local peaks along this path ---
        alts = [p['alt'] for p in pts]
        for i, p in enumerate(pts):
            if local_peaks(alts, i):
                pm = kml.newpoint(
                    name=f"Peak_{os.path.basename(fname)}_{i}",
                    description=f"Altitude: {p['alt']}" if p['alt'] else "Altitude unknown",
                    coords=[(p['lon'], p['lat'], p['alt'] if p['alt'] else 0)],
                )
                pm.style = peak_style

    # --- Add convex hull polygon (outline only) ---
    if hull_polygon is not None and not hull_polygon.is_empty:
        hull_coords = [(x, y) for x, y in hull_polygon.exterior.coords]
        pol = kml.newpolygon(name="Convex Hull",
                             outerboundaryis=[(lon, lat) for lon, lat in hull_coords])
        pol.style = hull_style
        pol.altitudemode = simplekml.AltitudeMode.clamptoground

    kml.save(output_path)
    print(f"Saved KML: {output_path}")


'''
- Entry point of the program.
- Collects file names from command line arguments.
- Automatically prepends the folder "FILES_FOR_FALL_2025_PROJECT" to each name.
- Ensures files exist before proceeding.
- Calls parse_gps_file() for each file.
- Collects all points across files for convex hull computation.
- Uses shapely's MultiPoint to compute convex hull of all GPS points.
- Calls build_kml() to generate final gps_results_pn2694.kml.

Important to note:
- This script expects filenames only (like file1.txt), not full paths.
- The FOLDER variable ensures we always look inside the right folder.
'''
def main():
    if len(sys.argv) < 2:
        print("Usage: python gps_parser.py file1.txt file2.txt ...")
        sys.exit(1)

    # --- Prepend folder path automatically ---
    files = [os.path.join(FOLDER, f) for f in sys.argv[1:]]
    for f in files:
        if not os.path.isfile(f):
            print(f"File not found: {f}")
            sys.exit(1)

    all_paths = []
    all_points_for_hull = []

    # --- Parse each file into points ---
    for f in files:
        pts = parse_gps_file(f)
        if pts:
            all_paths.append((f, pts))
            all_points_for_hull.extend([(p['lon'], p['lat']) for p in pts])

    # --- Compute convex hull if enough points ---
    hull = None
    if len(all_points_for_hull) >= 3:
        mp = MultiPoint(all_points_for_hull)
        hull = mp.convex_hull
    else:
        print("Not enough points for convex hull.")

    # --- Build the KML file ---
    build_kml(all_paths, OUTPUT_FILE, hull_polygon=hull)


if __name__ == "__main__":
    main()


