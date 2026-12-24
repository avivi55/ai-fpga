#!/usr/bin/env python3
"""
package_rootfs.py : Injection de binaires dans images/rootfs.cpio.gz 
                    et synchronisation automatique du Device Tree (rv32.dtb).
"""

import sys
import os
import re
import subprocess
import shutil

PROJ_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IMAGES_DIR = os.path.join(PROJ_ROOT, "images")
CPIO_FILE = os.path.join(IMAGES_DIR, "rootfs.cpio")
CPIO_GZ_FILE = os.path.join(IMAGES_DIR, "rootfs.cpio.gz")
DTS_FILE = os.path.join(PROJ_ROOT, "build", "arty", "arty.dts")
DTB_OUT = os.path.join(IMAGES_DIR, "rv32.dtb")
DTB_BUILD = os.path.join(PROJ_ROOT, "build", "arty", "arty.dtb")

def find_dtc():
    dtc = shutil.which("dtc")
    if dtc:
        return dtc
    vivado_dtc = "/home/jacques/Xilinx/2026.1/Vivado/bin/dtc"
    if os.path.exists(vivado_dtc):
        return vivado_dtc
    raise RuntimeError("dtc non trouvé dans PATH ni dans Vivado")

def inject_binary(bin_path, target_relpath):
    if not os.path.exists(bin_path):
        raise FileNotFoundError(f"Binaire source introuvable : {bin_path}")
    if not os.path.exists(CPIO_FILE):
        raise FileNotFoundError(f"Archive CPIO introuvable : {CPIO_FILE}")

    with open(CPIO_FILE, "rb") as f:
        data = f.read()

    trailer_magic = b"TRAILER!!!"
    idx = data.find(trailer_magic)
    if idx == -1:
        raise ValueError("Magic 'TRAILER!!!' introuvable dans rootfs.cpio")
    header_idx = data.rfind(b"070701", 0, idx)
    data_without_trailer = data[:header_idx]

    # Supprimer l'ancien enregistrement s'il existe déjà
    name_bytes = target_relpath.encode("ascii") + b"\0"
    target_idx = data_without_trailer.find(name_bytes)
    if target_idx != -1:
        old_record_header = data_without_trailer.rfind(b"070701", 0, target_idx)
        if old_record_header != -1:
            data_without_trailer = data_without_trailer[:old_record_header]

    with open(bin_path, "rb") as f:
        payload = f.read()

    namesize = len(name_bytes)
    filesize = len(payload)

    name_pad = (4 - ((110 + namesize) % 4)) % 4
    payload_pad = (4 - (filesize % 4)) % 4

    header = (
        f"070701"
        f"{1001:08x}"
        f"{0o100755:08x}"
        f"{0:08x}"
        f"{0:08x}"
        f"{1:08x}"
        f"{0:08x}"
        f"{filesize:08x}"
        f"{0:08x}"
        f"{0:08x}"
        f"{0:08x}"
        f"{0:08x}"
        f"{namesize:08x}"
        f"{0:08x}"
    ).encode("ascii")

    new_record = header + name_bytes + (b"\0" * name_pad) + payload + (b"\0" * payload_pad)
    trailer = data[header_idx:]

    final_cpio = data_without_trailer + new_record + trailer
    pad = (512 - (len(final_cpio) % 512)) % 512
    final_cpio += b"\0" * pad

    with open(CPIO_FILE, "wb") as f:
        f.write(final_cpio)
    print(f"[OK] {target_relpath} ({filesize} octets) injecté dans {CPIO_FILE}")

def update_dtb_and_compress():
    print(f"[*] Compression gzip de {CPIO_FILE} vers {CPIO_GZ_FILE}...")
    subprocess.run(["gzip", "-k", "-9", "-f", CPIO_FILE], check=True)
    sz = os.path.getsize(CPIO_GZ_FILE)
    end_addr = 0x41000000 + sz
    print(f"[OK] {CPIO_GZ_FILE} compressé : {sz} octets -> initrd-end: 0x{end_addr:08x}")

    if not os.path.exists(DTS_FILE):
        print(f"[WARN] {DTS_FILE} introuvable, mise à jour DTS ignorée.")
        return

    with open(DTS_FILE, "r") as f:
        dts = f.read()

    dts = re.sub(r'linux,initrd-end\s*=\s*<0x[0-9a-fA-F]+>;', f'linux,initrd-end   = <0x{end_addr:x}>;', dts)

    with open(DTS_FILE, "w") as f:
        f.write(dts)

    dtc_bin = find_dtc()
    subprocess.run([dtc_bin, "-O", "dtb", "-o", DTB_OUT, DTS_FILE], check=True)
    if os.path.exists(os.path.dirname(DTB_BUILD)):
        subprocess.run([dtc_bin, "-O", "dtb", "-o", DTB_BUILD, DTS_FILE], check=True)
    print(f"[OK] Device Tree synchronisé et recompilé dans {DTB_OUT} !")

def main():
    binaries = [
        (os.path.join(PROJ_ROOT, "sw", "nn_mnist"), "bin/nn_mnist"),
    ]
    accel_app = os.path.join(PROJ_ROOT, "sw", "accel_app")
    if os.path.exists(accel_app):
        binaries.append((accel_app, "bin/accel_app"))

    # Si des arguments sont passés : src_file [target_relpath]
    if len(sys.argv) > 1:
        src = sys.argv[1]
        tgt = sys.argv[2] if len(sys.argv) > 2 else f"bin/{os.path.basename(src)}"
        binaries = [(src, tgt)]

    for src, tgt in binaries:
        if os.path.exists(src):
            inject_binary(src, tgt)
        else:
            print(f"[SKIP] Fichier source {src} non présent.")

    update_dtb_and_compress()

if __name__ == "__main__":
    main()
