#!/usr/bin/env python3
"""
Flash a (large) raw disk image to a fastboot partition in small, independently
retried sparse slices.

Why: the Lenovo ThinkSmart View's USB path (front-panel USB3 through chained
hubs) throws intermittent `urb Protocol error` on any sustained transfer, and
`fastboot flash` aborts the whole flash on a single error. This splits the image
into small sparse slices (skipping all-zero regions) and flashes each as its own
`fastboot flash <part> <slice.simg>` with retries, so a glitch costs one small
retry instead of the entire multi-GB flash.

Usage:
    sparseflash.py IMAGE [--fastboot PATH] [--part userdata]
                         [--slice-mib 4] [--retries 6]
"""
import os, sys, struct, subprocess, tempfile, time, argparse

def make_sparse(total_blk, blk, start_blk, data):
    def dontcare(nb): return struct.pack('<HHII', 0xCAC3, 0, nb, 12)
    def raw(d):       return struct.pack('<HHII', 0xCAC1, 0, len(d)//blk, 12+len(d)) + d
    body, nchunks = b'', 0
    if start_blk > 0:
        body += dontcare(start_blk); nchunks += 1
    body += raw(data); nchunks += 1
    tail = total_blk - start_blk - len(data)//blk
    if tail > 0:
        body += dontcare(tail); nchunks += 1
    hdr = struct.pack('<IHHHHIIII', 0xED26FF3A, 1, 0, 28, 12, blk, total_blk, nchunks, 0)
    return hdr + body

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("image")
    ap.add_argument("--fastboot", default="fastboot")
    ap.add_argument("--part", default="userdata")
    ap.add_argument("--slice-mib", type=int, default=4)
    ap.add_argument("--retries", type=int, default=6)
    ap.add_argument("--blk", type=int, default=4096)
    a = ap.parse_args()

    sz = os.path.getsize(a.image)
    if sz % a.blk:
        sys.exit(f"image size {sz} not a multiple of block size {a.blk}")
    total_blk = sz // a.blk
    slice_blk = a.slice_mib * 1024 * 1024 // a.blk
    f = open(a.image, "rb")

    slices, b = [], 0
    while b < total_blk:
        n = min(slice_blk, total_blk - b)
        f.seek(b * a.blk); d = f.read(n * a.blk)
        if d.strip(b"\x00"):            # skip all-zero regions
            slices.append((b, n))
        b += n
    print(f"{sz} bytes / {total_blk} blks: {len(slices)} non-empty "
          f"{a.slice_mib} MiB slices to flash", flush=True)

    for i, (sb, nb) in enumerate(slices):
        f.seek(sb * a.blk); data = f.read(nb * a.blk)
        tf = tempfile.NamedTemporaryFile(delete=False, suffix=".simg")
        tf.write(make_sparse(total_blk, a.blk, sb, data)); tf.close()
        ok = False
        for _ in range(a.retries):
            r = subprocess.run([a.fastboot, "flash", a.part, tf.name],
                               capture_output=True, text=True, timeout=120)
            if r.returncode == 0 and ("OKAY" in r.stdout + r.stderr
                                      or "Finished" in r.stdout + r.stderr):
                ok = True; break
            time.sleep(2)
        os.unlink(tf.name)
        if not ok:
            sys.exit(f"slice {i+1}/{len(slices)} (blk {sb}) FAILED after {a.retries} tries")
        if i % 10 == 0 or i == len(slices) - 1:
            print(f"  {i+1}/{len(slices)} slices flashed", flush=True)
    print("ALL SLICES FLASHED OK", flush=True)

if __name__ == "__main__":
    main()
