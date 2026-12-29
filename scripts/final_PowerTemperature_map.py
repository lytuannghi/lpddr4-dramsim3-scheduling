#!/usr/bin/env python3
"""Plot the final power and temperature map of one layer (thermal build).

A DRAMsim3 build with the thermal model (cmake .. -DTHERMAL=1) writes
<output_prefix>final_temp.csv and <output_prefix>bank_pos.csv. This script
draws the power and the temperature of one layer of one case, with the bank
outlines, and saves two PNG files.

final_temp.csv has one map per case (column rank_channel_index): one case for
HBM and HMC, one per channel and rank (channel * ranks + rank) otherwise.

Example:
    python3 scripts/final_PowerTemperature_map.py -p out/dramsim3 -l 0 -o out/
"""

import argparse
import sys
import warnings

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.patches import Rectangle  # noqa: E402


def load(prefix, case):
    # final_temp.csv: rank_channel_index,x,y,z,power,temperature
    path = prefix + "final_temp.csv"
    with warnings.catch_warnings():  # numpy warns about a header-only file
        warnings.simplefilter("ignore", UserWarning)
        pt = np.genfromtxt(path, delimiter=",", skip_header=1, ndmin=2)
    if pt.size == 0:
        sys.exit("no data in %s" % path)
    cases = np.unique(pt[:, 0]).astype(int)
    pt = pt[pt[:, 0] == case]
    if pt.size == 0:
        sys.exit("no row of case %d in %s (cases: %s)"
                 % (case, path, " ".join(str(c) for c in cases)))
    # bank_pos.csv: vault_id,bank_id,start_x,end_x,start_y,end_y,z
    bpos = np.genfromtxt(prefix + "bank_pos.csv", delimiter=",", skip_header=1,
                         ndmin=2)
    return pt, bpos


def to_grid(pt):
    xs, ys, zs = (pt[:, i].astype(int) for i in (1, 2, 3))
    shape = (xs.max() + 1, ys.max() + 1, zs.max() + 1)
    power = np.zeros(shape)
    temperature = np.zeros(shape)
    power[xs, ys, zs] = pt[:, 4]
    temperature[xs, ys, zs] = pt[:, 5]
    return power, temperature


def plot_layer(values, bpos, layer, title, path):
    plt.figure()
    plt.imshow(values[:, :, layer], aspect="auto")
    ax = plt.gca()
    for row in bpos:
        if int(row[6]) != layer:
            continue
        x0, y0 = row[2], row[4]
        w = row[3] - row[2] + 1
        h = row[5] - row[4] + 1
        ax.add_patch(Rectangle((y0 - 0.5, x0 - 0.5), h, w, fill=None,
                               edgecolor="r"))
        ax.text(y0 - 0.5 + h / 4, x0 - 0.5 + w / 2,
                "R%dB%d" % (int(row[0]), int(row[1])), color="r")
    ax.set_xlabel("Y (column)")
    ax.set_ylabel("X (row)")
    ax.set_title("%s (layer %d)" % (title, layer))
    plt.colorbar()
    plt.savefig(path)
    plt.close()
    print("wrote", path)


def main():
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-p", "--prefix", required=True,
                    help="output prefix of the run, e.g. out/dramsim3")
    ap.add_argument("-l", "--layer", type=int, required=True,
                    help="layer index (z) to plot")
    ap.add_argument("--case", type=int, default=0,
                    help="case to plot: rank_channel_index of final_temp.csv "
                         "(default 0)")
    ap.add_argument("-o", "--out", default="",
                    help="prefix of the PNG files (default: current directory)")
    args = ap.parse_args()

    pt, bpos = load(args.prefix, args.case)
    power, temperature = to_grid(pt)
    top = power.shape[2] - 1
    if not 0 <= args.layer <= top:
        sys.exit("layer must be in [0, %d]" % top)
    print("case %d, grid (x, y, z): %s" % (args.case, power.shape))
    case = ", case %d" % args.case
    plot_layer(power, bpos, args.layer, "Power" + case,
               "%sfinal_power_layer%d.png" % (args.out, args.layer))
    plot_layer(temperature, bpos, args.layer, "Temperature" + case,
               "%sfinal_temperature_layer%d.png" % (args.out, args.layer))


if __name__ == "__main__":
    main()
