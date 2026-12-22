# =========================================================================
# PROYEK UAS OS2103 PEMROGRAMAN DAN OSEANOGRAFI KOMPUTASI
# Judul     : Ocean Survival: Submarine Adventure 3D (Hybrid Fortran + Ursina)
# -------------------------------------------------------------------------
# Satu file lengkap (tidak perlu file fortran_bridge.py terpisah):
#   - Mendeteksi otomatis .exe Fortran terbaru (PDOKBRAINGAME.exe /
#     gamebrain.exe / ocean_brain.exe) di folder ini atau subfolder "GAME PDOK"
#   - Komunikasi input.txt / state.txt @ 10 Hz + interpolasi visual 60 FPS
#   - Mendukung pilih map (1..3) DAN pilih misi (0=semua 1-4, 1..4=misi tunggal)
#   - Lengan robotik ROV multi-sendi interaktif + animasi sampling CTD [F]
#     (aktif di semua mode kamera termasuk COCKPIT)
#   - Jika .exe Fortran tidak ditemukan -> otomatis ENGINE: PYTHON FALLBACK
#     (mendukung pilih misi 0..4 + opsi pembacaan data WOA23 .nc/.dat)
#
# File WOA23 CSV untuk Fortran (taruh satu folder dengan .exe Fortran):
#   woa23_decav_t00mn01.csv, woa23_decav_s00mn01.csv, woa23_all_o00mn01.csv
# Kebutuhan: pip install ursina   (opsional untuk .nc: numpy xarray netCDF4)
# =========================================================================

from ursina import *
import math
import random
import os
import datetime
import subprocess
import importlib

# Folder tempat file skrip ini berada (aman walau dijalankan dari cwd lain)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

def path_lokal(nama_file):
    return os.path.join(BASE_DIR, nama_file)

def c255(r, g, b, a=255):
    cr = max(0.0, min(255.0, float(r))) / 255.0
    cg = max(0.0, min(255.0, float(g))) / 255.0
    cb = max(0.0, min(255.0, float(b))) / 255.0
    ca = max(0.0, min(255.0, float(a))) / 255.0
    return Color(cr, cg, cb, ca)

# =========================================================================
# DETEKSI OTOMATIS BINARY OTAK FORTRAN & FILE WOA23
# =========================================================================
EXE_CANDIDATES = (
    "PDOKBRAINGAME.exe",
    "gamebrain.exe",
    "ocean_brain.exe",
    "ocean_brain_main.exe",
    "PDOKBRAINGAME",
    "gamebrain",
)
SEARCH_DIRS = (
    BASE_DIR,
    os.path.join(BASE_DIR, "GAME PDOK"),
    os.path.join(BASE_DIR, "GAME PDOK", "Debug"),
    os.path.join(BASE_DIR, "GAME PDOK", "Release"),
)
WOA_RAW_FILES = (
    "woa23_decav_t00mn01.csv",
    "woa23_decav_s00mn01.csv",
    "woa23_all_o00mn01.csv",
)

def cari_exe_fortran():
    ditemukan = []
    seen = set()
    for folder in SEARCH_DIRS:
        if not os.path.isdir(folder):
            continue
        for cand in EXE_CANDIDATES:
            full_path = os.path.join(folder, cand)
            if os.path.isfile(full_path):
                norm_key = os.path.normcase(os.path.abspath(full_path))
                if norm_key not in seen:
                    seen.add(norm_key)
                    ditemukan.append(os.path.abspath(full_path))
    if not ditemukan:
        return None
    # Pilih hasil build paling baru jika terdapat beberapa file .exe
    ditemukan.sort(key=lambda p: os.path.getmtime(p), reverse=True)
    return ditemukan[0]

FORTRAN_EXE = cari_exe_fortran()
FORTRAN_WORK_DIR = os.path.dirname(FORTRAN_EXE) if FORTRAN_EXE else BASE_DIR
FORTRAN_EXE_NAME = os.path.basename(FORTRAN_EXE) if FORTRAN_EXE else "gamebrain.exe"
USE_FORTRAN_STARTUP = FORTRAN_EXE is not None

def path_fortran(nama_file):
    return os.path.join(FORTRAN_WORK_DIR, nama_file)

INPUT_TXT = path_fortran("input.txt")
STATE_TXT = path_fortran("state.txt")
FORTRAN_REPORT_TXT = path_fortran("laporan_misi.txt")
REPORT_TXT = path_lokal("mission_report_3d.txt")

WOA_RAW_ADA = []
WOA_RAW_HILANG = []
PROFIL_CSV_FORTRAN = set()

def cek_file_woa_fortran():
    global WOA_RAW_ADA, WOA_RAW_HILANG
    WOA_RAW_ADA = [fn for fn in WOA_RAW_FILES if os.path.isfile(path_fortran(fn))]
    WOA_RAW_HILANG = [fn for fn in WOA_RAW_FILES if fn not in WOA_RAW_ADA]
    PROFIL_CSV_FORTRAN.clear()
    for pid in (1, 2, 3):
        if os.path.isfile(path_fortran(f"ctd_map{pid}.csv")):
            PROFIL_CSV_FORTRAN.add(pid)

def baca_status_woa_fortran():
    if not os.path.isfile(FORTRAN_REPORT_TXT):
        return None
    try:
        with open(FORTRAN_REPORT_TXT, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                if line.startswith("Sumber Data"):
                    return line.split(":", 1)[1].strip() if ":" in line else line.strip()
    except Exception:
        return None
    return None

cek_file_woa_fortran()

if USE_FORTRAN_STARTUP:
    print(f"[ENGINE] Fortran terdeteksi (terbaru): {FORTRAN_EXE}")
    print(f"[ENGINE] Folder kerja Fortran        : {FORTRAN_WORK_DIR}")
    print(
        f"[DATA]   CSV WOA23 asli              : {len(WOA_RAW_ADA)}/3 ditemukan"
        + (f" (kurang: {', '.join(WOA_RAW_HILANG)})" if WOA_RAW_HILANG else " (lengkap)")
    )
    print(f"[DATA]   Cache ctd_map1..3.csv       : {sorted(PROFIL_CSV_FORTRAN) if PROFIL_CSV_FORTRAN else 'belum ada'}")
else:
    print("[ENGINE] .exe Fortran tidak ditemukan -> memakai Python Fallback.")

app = Ursina(title='Ocean Survival: Submarine Adventure 3D (OS2103)', borderless=False)

# =========================================================================
# KONSTANTA FISIKA & DATASET PROFIL OSEANOGRAFI
# =========================================================================
G = 9.81
P_ATM = 101325.0
BATAS_PETA = 235.0
FORTRAN_STEP_DT = 0.10
FORTRAN_MAX_BAR = 22.0
PYTHON_MAX_BAR = 26.0
RADIUS_ZONA_FORTRAN = 20.0
RADIUS_ZONA_PYTHON = 15.0

# Pengaturan kemiringan visual kapal (derajat)
PITCH_GAIN = 1.5
PITCH_MAX = 5.0
ROLL_GAIN = 4.0
ROLL_MAX = 5.0

# Pengaturan file data WOA23 opsional (.nc untuk Python Fallback)
WOA_T = path_lokal("woa23_B5C2_t00_04.nc")
WOA_S = path_lokal("woa23_B5C2_s00_04.nc")
WOA_CACHE = path_lokal("dataset_ctd_woa.dat")

WOA_LEVELS = [0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100, 125, 150, 175, 200, 225, 250]
WOA_LOKASI = {
    1: (11.33, 142.2),   # Challenger Deep, Palung Mariana
    2: (20.0, 38.5),     # Laut Merah tengah
}

TOLERANSI_LAPISAN = 8.0

MISI_NAMES_FORTRAN = {
    0: "Semua Misi (1-4 berurutan)",
    1: "Termoklin (|dT/dz| maks)",
    2: "Haloklin (|dS/dz| maks)",
    3: "Oksiklin (|dO2/dz| maks)",
    4: "Sumbu SOFAR (c minimum)",
}

MISI_SHORT_FORTRAN = {
    0: "Semua Misi",
    1: "Termoklin",
    2: "Haloklin",
    3: "Oksiklin",
    4: "Sumbu SOFAR",
}

OCEAN_PROFILES = {
    1: {
        "nama": "Palung Mariana (Samudra Pasifik)",
        "deskripsi": "",
        "arus_x": 0.30,
        "arus_z": 0.18,
        "surface_col": (16, 128, 178),
        "deep_col": (4, 24, 52),
        "var_misi": "suhu",
        "rentang": (30.0, 225.0),
        "data": [
            (0.0,   28.5, 34.50),
            (25.0,  28.1, 34.55),
            (50.0,  24.0, 34.80),
            (90.0,  16.5, 34.70),
            (130.0, 11.8, 34.55),
            (170.0,  8.9, 34.48),
            (220.0,  6.8, 34.45),
            (280.0,  5.2, 34.44),
        ],
        "oksigen_fallback": [
            (0.0, 205.0), (25.0, 205.0), (50.0, 190.0), (90.0, 150.0),
            (130.0, 110.0), (170.0, 85.0), (220.0, 70.0), (280.0, 60.0),
        ],
    },
    2: {
        "nama": "Laut Merah (Hypersaline Basin)",
        "deskripsi": "",
        "arus_x": -0.22,
        "arus_z": 0.25,
        "surface_col": (20, 138, 168),
        "deep_col": (6, 32, 58),
        "var_misi": "densitas",
        "rentang": (30.0, 225.0),
        "data": [
            (0.0,   30.0, 40.20),
            (25.0,  29.2, 40.35),
            (50.0,  27.5, 40.50),
            (90.0,  24.8, 40.60),
            (130.0, 22.6, 40.65),
            (170.0, 21.9, 40.68),
            (220.0, 21.6, 40.70),
            (280.0, 21.5, 40.70),
        ],
        "oksigen_fallback": [
            (0.0, 180.0), (25.0, 178.0), (50.0, 165.0), (90.0, 120.0),
            (130.0, 85.0), (170.0, 70.0), (220.0, 62.0), (280.0, 58.0),
        ],
    },
    3: {
        "nama": "Fjord Norwegia (Atlantik Utara)",
        "deskripsi": "",
        "arus_x": 0.15,
        "arus_z": -0.28,
        "surface_col": (18, 110, 145),
        "deep_col": (3, 20, 42),
        "var_misi": "salinitas",
        "rentang": (5.0, 100.0),
        "data": [
            (0.0,   6.5, 18.00),
            (25.0,  5.8, 30.50),
            (50.0,  5.2, 33.80),
            (90.0,  4.8, 34.50),
            (130.0, 4.5, 34.80),
            (170.0, 4.2, 34.90),
            (220.0, 4.0, 34.95),
            (280.0, 3.8, 35.00),
        ],
        "oksigen_fallback": [
            (0.0, 340.0), (25.0, 350.0), (50.0, 335.0), (90.0, 320.0),
            (130.0, 310.0), (170.0, 300.0), (220.0, 295.0), (280.0, 290.0),
        ],
    },
}

NAMA_LAPISAN = {
    "suhu": "termoklin",
    "salinitas": "haloklin",
    "densitas": "piknoklin",
    "oksigen": "oksiklin",
}
SATUAN_GRAD = {
    "suhu": "degC/m",
    "salinitas": "PSU/m",
    "densitas": "kg/m3 per m",
    "oksigen": "umol/kg per m",
}
PROFIL_WOA = set()

# =========================================================================
# FUNGSI FISIKA & KONTUR DASAR LAUT
# =========================================================================
def tinggi_dasar_fortran(x, z):
    y_sb = (
        -96.0 - 0.44 * x - 0.22 * z
        + 20.0 * math.tanh((-x - 5.0) / 48.0)
        + 10.0 * math.sin(x * 0.04) * math.cos(z * 0.04)
    )
    return max(-248.0, min(-24.0, y_sb))

def tinggi_dasar_python(x, z):
    dist_center = math.sqrt(x * x + z * z)
    ridge = (
        14.0 * math.sin(x * 0.028) * math.cos(z * 0.028)
        + 7.5 * math.sin(x * 0.065 + z * 0.045)
        + 3.5 * math.cos(x * 0.13 - z * 0.11)
    )
    cliff = max(0.0, (dist_center - 155.0) * 0.95)
    return min(-110.0, -246.0 + ridge + cliff)

def tinggi_dasar_mesh(x, z):
    if USE_FORTRAN_STARTUP:
        return tinggi_dasar_fortran(x, z)
    return tinggi_dasar_python(x, z)

def interpolasi_linear(profil_data, depth_target):
    if depth_target <= profil_data[0][0]:
        return profil_data[0][1], profil_data[0][2]
    if depth_target >= profil_data[-1][0]:
        return profil_data[-1][1], profil_data[-1][2]

    for i in range(len(profil_data) - 1):
        z1, t1, s1 = profil_data[i]
        z2, t2, s2 = profil_data[i + 1]
        if z1 <= depth_target <= z2:
            denom = z2 - z1
            ratio = (depth_target - z1) / denom if denom > 0 else 0.0
            return t1 + ratio * (t2 - t1), s1 + ratio * (s2 - s1)
    return profil_data[-1][1], profil_data[-1][2]

def interpolasi_1d(profil_pairs, depth_target):
    if depth_target <= profil_pairs[0][0]:
        return profil_pairs[0][1]
    if depth_target >= profil_pairs[-1][0]:
        return profil_pairs[-1][1]
    for i in range(len(profil_pairs) - 1):
        z1, v1 = profil_pairs[i]
        z2, v2 = profil_pairs[i + 1]
        if z1 <= depth_target <= z2:
            denom = z2 - z1
            ratio = (depth_target - z1) / denom if denom > 0 else 0.0
            return v1 + ratio * (v2 - v1)
    return profil_pairs[-1][1]

def hitung_densitas(suhu, salinitas):
    return 1025.0 + 0.78 * (salinitas - 35.0) - 0.20 * (suhu - 20.0)

def hitung_bunyi_mackenzie(t, s, d):
    return (
        1448.96 + 4.591 * t - 5.304e-2 * (t ** 2) + 2.374e-4 * (t ** 3)
        + 1.340 * (s - 35.0) + 1.630e-2 * d + 1.675e-7 * (d ** 2)
        - 1.025e-2 * t * (s - 35.0) - 7.139e-13 * t * (d ** 3)
    )

# =========================================================================
# BRIDGE KOMUNIKASI PYTHON <-> FORTRAN (input.txt & state.txt)
# =========================================================================
def _pf(tok):
    return float(tok.replace("D", "E").replace("d", "e"))

def _pi(tok):
    return int(round(_pf(tok)))

class FortranBridge:
    def __init__(self, exe_path, work_dir):
        self.exe_path = exe_path
        self.work_dir = work_dir
        self.last_error = ""

    def _run_exe(self, timeout_s=5.0):
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        subprocess.run(
            [self.exe_path],
            cwd=self.work_dir,
            check=True,
            timeout=timeout_s,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=flags,
        )

    def _write_input(self, mode, map_id, seed_in, id_misi, thrust, belok, pompa, hover, sample, dt):
        with open(INPUT_TXT, "w", encoding="utf-8") as f:
            # Baris 1: mode  id_map  seed_in  id_misi (0=semua, 1..4=pilihan)
            f.write(f"{int(mode)} {int(map_id)} {int(seed_in)} {int(id_misi)}\n")
            f.write(f"{thrust:.4f} {belok:.4f} {pompa:.4f} {int(hover)} {int(sample)} {dt:.4f}\n")

    def _read_state(self):
        with open(STATE_TXT, "r", encoding="utf-8") as f:
            lines = [ln.strip() for ln in f if ln.strip()]
        if len(lines) < 9:
            raise ValueError(f"Format state.txt tidak lengkap ({len(lines)} baris).")

        l0 = lines[0].split()
        l1 = lines[1].split()
        l2 = lines[2].split()
        l3 = lines[3].split()
        l4 = lines[4].split()

        missions = []
        for idx in range(4):
            lm = lines[5 + idx].split()
            missions.append({
                "id": idx + 1,
                "status": _pi(lm[0]),
                "tx": _pf(lm[1]),
                "ty": _pf(lm[2]),
                "tz": _pf(lm[3]),
                "progres": _pf(lm[4]),
                "jarak": _pf(lm[5]),
            })

        # Baris ke-10 (opsional): 0=semua 4 misi, 1..4=misi pilihan
        misi_pilihan = 0
        if len(lines) >= 10:
            try:
                toks9 = lines[9].split()
                if toks9:
                    mp = _pi(toks9[0])
                    if 0 <= mp <= 4:
                        misi_pilihan = mp
            except Exception:
                misi_pilihan = 0

        return {
            "map_aktif": _pi(l0[0]),
            "efek_kode": _pi(l0[1]),
            "misi_aktif": _pi(l0[2]),
            "misi_selesai": _pi(l0[3]),
            "info_sample": _pi(l0[4]),
            "pos_x": _pf(l1[0]),
            "pos_y": _pf(l1[1]),
            "pos_z": _pf(l1[2]),
            "vel_x": _pf(l1[3]),
            "vel_y": _pf(l1[4]),
            "vel_z": _pf(l1[5]),
            "yaw": _pf(l1[6]),
            "kedalaman": _pf(l2[0]),
            "dasar_laut": _pf(l2[1]),
            "tekanan_bar": _pf(l2[2]),
            "cahaya": _pf(l2[3]),
            "ballast": _pf(l2[4]),
            "gaya_net": _pf(l2[5]),
            "suhu": _pf(l3[0]),
            "salinitas": _pf(l3[1]),
            "densitas": _pf(l3[2]),
            "oksigen_air": _pf(l3[3]),
            "cepat_bunyi": _pf(l3[4]),
            "hull": _pf(l4[0]),
            "udara": _pf(l4[1]),
            "baterai": _pf(l4[2]),
            "termal": _pf(l4[3]),
            "waktu": _pf(l4[4]),
            "missions": missions,
            "misi_pilihan": misi_pilihan,
            "state_lines": len(lines),
        }

    def reset(self, map_id, seed_in, id_misi):
        try:
            self._write_input(0, map_id, seed_in, id_misi, 0.0, 0.0, 0.0, 0, 0, 0.05)
            # mode=0 memindai ulang 3 CSV WOA23 asli -> beri timeout lebih longgar
            self._run_exe(timeout_s=25.0)
            self.last_error = ""
            return self._read_state()
        except Exception as err:
            self.last_error = str(err)
            return None

    def step(self, map_id, seed_in, id_misi, thrust, belok, pompa, hover, sample, dt):
        try:
            self._write_input(1, map_id, seed_in, id_misi, thrust, belok, pompa, hover, sample, dt)
            self._run_exe(timeout_s=5.0)
            self.last_error = ""
            return self._read_state()
        except Exception as err:
            self.last_error = str(err)
            return None

bridge = FortranBridge(FORTRAN_EXE, FORTRAN_WORK_DIR) if USE_FORTRAN_STARTUP else None

# ------------------------- EKSTRAKSI & PEMBACAAN DATA WOA23 (.nc opsional) --
def ekstrak_woa():
    if not (os.path.exists(WOA_T) and os.path.exists(WOA_S)):
        print("[DATA] File WOA23 (.nc) tidak ditemukan -> pakai data fallback.")
        return None
    try:
        np = importlib.import_module("numpy")
        xr = importlib.import_module("xarray")
        hasil = {}
        with xr.open_dataset(WOA_T, decode_times=False) as ds_t, \
             xr.open_dataset(WOA_S, decode_times=False) as ds_s:
            T = ds_t["t_an"].squeeze()
            S = ds_s["s_an"].squeeze()
            for pid, (lat, lon) in WOA_LOKASI.items():
                kolom = None
                for r in (0.0, 0.25, 0.5, 0.75, 1.0):
                    for dla in (-r, 0.0, r):
                        for dlo in (-r, 0.0, r):
                            t = T.sel(lat=lat + dla, lon=lon + dlo, method="nearest").sel(
                                depth=WOA_LEVELS, method="nearest"
                            )
                            s = S.sel(lat=lat + dla, lon=lon + dlo, method="nearest").sel(
                                depth=WOA_LEVELS, method="nearest"
                            )
                            if np.isfinite(t.values).all() and np.isfinite(s.values).all():
                                kolom = (float(t.lat.item()), float(t.lon.item()), t.values, s.values)
                                break
                        if kolom:
                            break
                    if kolom:
                        break
                if kolom is None:
                    print(f"[DATA] Profil {pid}: tidak ada kolom valid -> pakai fallback.")
                    continue
                la2, lo2, tv, sv = kolom
                print(f"[DATA] Profil {pid}: WOA23 di {la2:.2f}N {lo2:.2f}E")
                hasil[pid] = [(float(z), float(a), float(b)) for z, a, b in zip(WOA_LEVELS, tv, sv)]
        return hasil if hasil else None
    except Exception as err:
        print(f"[DATA] Gagal membuka WOA23 ({err}) -> pakai data fallback.")
        return None

def muat_dataset_ctd():
    tmp = {}
    if os.path.exists(WOA_CACHE):
        try:
            with open(WOA_CACHE, "r", encoding="utf-8") as f:
                for line in f:
                    if line.startswith("#") or not line.strip():
                        continue
                    parts = line.split()
                    if len(parts) != 4:
                        continue
                    pid, z, t, s = parts
                    tmp.setdefault(int(pid), []).append((float(z), float(t), float(s)))
            print(f"[DATA] Memakai cache {WOA_CACHE}")
        except Exception as err:
            print(f"[DATA] Cache {WOA_CACHE} bermasalah ({err}) -> diabaikan.")
            tmp = {}
    else:
        tmp = ekstrak_woa() or {}
        if tmp:
            try:
                with open(WOA_CACHE, "w", encoding="utf-8") as f:
                    f.write("# SUMBER: World Ocean Atlas 2023 (1991-2020, tahunan, 0.25 deg)\n")
                    f.write("# Profil_ID  Depth(m)  Temp(degC)  Salinity(PSU)\n")
                    for pid, rows in tmp.items():
                        for z, t, s in rows:
                            f.write(f"{pid}  {z:6.1f}  {t:6.2f}  {s:6.2f}\n")
                print(f"[DATA] Cache disimpan ke {WOA_CACHE}")
            except Exception as err:
                print(f"[DATA] Gagal menyimpan cache ({err}).")

    for pid, rows in tmp.items():
        if pid in OCEAN_PROFILES and len(rows) >= 2:
            OCEAN_PROFILES[pid]["data"] = sorted(rows)
            PROFIL_WOA.add(pid)

def cari_lapisan_gradien(data, variabel, z_min=5.0, z_max=225.0):
    best_g, best_z = 0.0, (z_min + z_max) / 2.0
    for (z1, t1, s1), (z2, t2, s2) in zip(data, data[1:]):
        if z2 <= z1:
            continue
        zm = (z1 + z2) / 2.0
        if not (z_min <= zm <= z_max):
            continue
        if variabel == "suhu":
            v1, v2 = t1, t2
        elif variabel == "salinitas":
            v1, v2 = s1, s2
        else:
            v1, v2 = hitung_densitas(t1, s1), hitung_densitas(t2, s2)
        g = abs(v2 - v1) / (z2 - z1)
        if g > best_g:
            best_g, best_z = g, zm
    return best_z, best_g

def cari_lapisan_1d(pairs, z_min=5.0, z_max=225.0):
    best_g, best_z = 0.0, (z_min + z_max) / 2.0
    for (z1, v1), (z2, v2) in zip(pairs, pairs[1:]):
        if z2 <= z1:
            continue
        zm = (z1 + z2) / 2.0
        if not (z_min <= zm <= z_max):
            continue
        g = abs(v2 - v1) / (z2 - z1)
        if g > best_g:
            best_g, best_z = g, zm
    return best_z, best_g

def cari_target_python(pinfo, id_misi):
    data = pinfo["data"]
    if id_misi == 1:
        z, g = cari_lapisan_gradien(data, "suhu", 5.0, 225.0)
        return clamp(z, 20.0, 180.0), f"Termoklin di {z:.0f} m (|dT/dz| {g:.2f} degC/m)"
    if id_misi == 2:
        z, g = cari_lapisan_gradien(data, "salinitas", 5.0, 225.0)
        return clamp(z, 20.0, 180.0), f"Haloklin di {z:.0f} m (|dS/dz| {g:.2f} PSU/m)"
    if id_misi == 3:
        z, g = cari_lapisan_1d(pinfo["oksigen_fallback"], 5.0, 225.0)
        return clamp(z, 20.0, 180.0), f"Oksiklin di {z:.0f} m (|dO2/dz| {g:.2f} umol/kg/m)"
    if id_misi == 4:
        best_c = None
        best_z = data[0][0]
        for z, t, s in data:
            c = hitung_bunyi_mackenzie(t, s, z)
            if best_c is None or c < best_c:
                best_c = c
                best_z = z
        dz = clamp(best_z, 20.0, 180.0)
        return dz, f"Sumbu SOFAR di {dz:.0f} m (c min {best_c:.1f} m/s)"
    z, g = cari_lapisan_gradien(data, pinfo["var_misi"], *pinfo["rentang"])
    return clamp(z, 20.0, 180.0), (
        f"Sampel {NAMA_LAPISAN[pinfo['var_misi']]} di {z:.0f} m "
        f"(gradien {g:.2f} {SATUAN_GRAD[pinfo['var_misi']]})"
    )

muat_dataset_ctd()
for _pid, _p in OCEAN_PROFILES.items():
    _z, _g = cari_lapisan_gradien(_p["data"], _p["var_misi"], *_p["rentang"])
    _p["deskripsi"] = (
        f"Default Python: {NAMA_LAPISAN[_p['var_misi']]} di +/-{_z:.0f} m "
        f"({_g:.2f} {SATUAN_GRAD[_p['var_misi']]})"
    )

def simpan_laporan_misi(state):
    try:
        mp = state["misi_pilihan_aktif"]
        target_total = 1 if (state["use_fortran"] and mp > 0) else 4
        with open(REPORT_TXT, "w", encoding="utf-8") as f:
            f.write("============================================================\n")
            f.write("      LAPORAN MISI OCEAN SURVIVAL: SUBMARINE ADVENTURE 3D   \n")
            f.write("============================================================\n")
            f.write(f"Waktu Eksekusi     : {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write(
                f"Engine Fisika      : "
                f"{'FORTRAN (' + state['fortran_exe_name'] + ')' if state['use_fortran'] else 'PYTHON FALLBACK'}\n"
            )
            f.write(f"Wilayah Perairan   : {state['nama_profil']}\n")
            f.write(f"Mode Misi          : {MISI_NAMES_FORTRAN[mp] if state['use_fortran'] else MISI_NAMES_FORTRAN[state['misi_pilihan']]}\n")
            f.write(f"Sumber Data CTD    : {state['sumber_data']}\n")
            f.write(f"Status Misi        : {state['status_akhir']}\n")
            if state["alasan_gagal"]:
                f.write(f"Penyebab Kegagalan : {state['alasan_gagal']}\n")
            f.write(f"Target Aktif/Akhir : {state['misi_label']}\n")
            f.write(
                f"Koordinat Akhir    : X={state['pos'].x:.1f}m, Y={state['pos'].z:.1f}m, "
                f"Depth={state['depth']:.1f}m\n"
            )
            f.write(f"T/S/O2/c Akhir     : {state['suhu']:.2f} degC / {state['salinitas']:.2f} PSU / "
                    f"{state['oksigen_air']:.1f} umol/kg / {state['cepat_bunyi']:.1f} m/s\n")
            f.write(f"Tekanan Akhir      : {state['tekanan_bar']:.2f} Bar (Maks: {state['max_bar']:.1f} Bar)\n")
            f.write(f"Hull/Udara/Bat/Trm : {state['hull']:.1f}% / {state['oksigen']:.1f}% / "
                    f"{state['baterai']:.1f}% / {state['termal']:.1f}%\n")
            f.write(f"Durasi Misi        : {state['waktu']:.1f} detik\n")
            f.write(f"Skor Akhir Pilot   : {state['skor']:.2f} / 1000.00\n")
            if state["use_fortran"]:
                f.write("------------------------------------------------------------\n")
                f.write(f"Ringkasan Misi Fortran ({state['misi_selesai']}/{target_total} selesai):\n")
                for k in range(1, 5):
                    rec = state["recorded_missions"].get(k)
                    nm = MISI_NAMES_FORTRAN[k]
                    if rec:
                        f.write(
                            f"  [{k}] {nm}: SELESAI di {rec['depth']:.1f}m | "
                            f"T={rec['T']:.2f}C S={rec['S']:.2f}PSU "
                            f"rho={rec['rho']:.2f} O2={rec['O2']:.1f} c={rec['c']:.1f}m/s\n"
                        )
                    elif mp > 0 and k != mp:
                        f.write(f"  [{k}] {nm}: (tidak dipilih)\n")
                    else:
                        f.write(f"  [{k}] {nm}: belum selesai\n")
            f.write("============================================================\n")
    except Exception as err:
        print(f"[LAPORAN] Gagal menyimpan laporan ({err}).")

# =========================================================================
# STATE GLOBAL SIMULASI KAPAL SELAM 3D
# =========================================================================
game_state = {
    "mode": "MENU",
    "use_fortran": USE_FORTRAN_STARTUP,
    "fortran_exe_name": FORTRAN_EXE_NAME,
    "exe_lama_warning": False,
    "seed": 12345,
    "profil_id": 1,
    "misi_pilihan": 0,          # dipilih user di menu: 0=semua, 1..4=tunggal
    "misi_pilihan_aktif": 0,    # yang benar-benar dijalankan Fortran (dari state.txt)
    "nama_profil": "",
    "sumber_data": "",
    "misi_label": "",
    "profil_data": [],
    "arus_x": 0.0,
    "arus_z": 0.0,
    "surface_col": (16, 128, 178),
    "deep_col": (4, 24, 52),
    "camera_mode": "EXT_WIDE",
    "cam_dist": 28.0,
    "cam_orbit_yaw": 0.0,
    "cam_orbit_pitch": 16.0,
    "smooth_cam_yaw": 0.0,
    "smooth_cam_pitch": 16.0,
    "ignore_mouse_delta": False,
    "pos": Vec3(0, 0, 0),
    "target_render_pos": Vec3(0, 0, 0),
    "vel": Vec3(0, 0, 0),
    "yaw": 0.0,
    "target_render_yaw": 0.0,
    "yaw_rate": 0.0,
    "pitch": 0.0,
    "roll": 0.0,
    "depth": 0.0,
    "dasar_laut": 96.0,
    "auto_stop": False,
    "vol_kapal": 12.0,
    "massa_kosong": 11850.0,
    "massa_ballast": 420.0,
    "max_ballast": 1200.0,
    "max_bar": FORTRAN_MAX_BAR if USE_FORTRAN_STARTUP else PYTHON_MAX_BAR,
    "hull": 100.0,
    "oksigen": 100.0,       # Udara (Fortran) / Oksigen (Python)
    "baterai": 100.0,
    "termal": 100.0,
    "cahaya": 1.0,
    "waktu": 0.0,
    "max_waktu": 300.0,
    "target_depth": 120.0,
    "target_pos": Vec3(35.0, -120.0, 55.0),
    "arm_progress": 0.0,
    "py_zone_state": "OUT", # status zona Python fallback: OUT / SPEED_WAIT / READY / SAMPLING
    "suhu": 28.5,
    "salinitas": 34.5,
    "rho": 1022.9,
    "oksigen_air": 205.0,
    "cepat_bunyi": 1542.0,
    "tekanan_bar": 1.01,
    "fb": 0.0,
    "w": 0.0,
    "fnet_z": 0.0,
    "kondisi_vertikal": "NEUTRAL",
    "misi_aktif": 1,
    "misi_selesai": 0,
    "info_sample": 0,
    "missions": [],
    "recorded_missions": {},
    "efek_kode": 0,
    "explosion_timer": 0.0,
    "complete_timer": 0.0,
    "status_akhir": "",
    "alasan_gagal": "",
    "skor": 0.0,
}

# State animasi lengan robotik ROV & efek pengambilan data
arm_anim = {
    "cycle_t": 0.0,
    "burst_timer": 0.0,
    "ring_timer": 0.0,
    "sh_yaw": 18.0,
    "sh_pitch": 28.0,
    "el_pitch": -58.0,
    "wrist_z": 1.10,
    "wrist_roll": 0.0,
    "jaw_open": 12.0,
    "last_mode": "IDLE",
    "orb_active": False,
}

# =========================================================================
# DUNIA 3D BAWAH LAUT BERKONTUR & PENCAHAYAAN
# =========================================================================
window.color = c255(16, 128, 178)
scene.fog_color = c255(16, 128, 178)
scene.fog_density = 0.0046

sun_light = DirectionalLight(y=80, rotation=(65, -35, 0), color=c255(170, 225, 250))
ambient_light = AmbientLight(color=c255(65, 105, 135))

sea_surface_main = Entity(
    model='plane',
    scale=(750, 1, 750),
    y=0.3,
    color=c255(45, 205, 245, 120),
    double_sided=True,
)
sea_surface_glow = Entity(
    model='plane',
    scale=(750, 1, 750),
    y=0.0,
    color=c255(120, 240, 255, 55),
    double_sided=True,
)

god_rays = []
random.seed(101)
for _ in range(18):
    gx = random.uniform(-140, 140)
    gz = random.uniform(-140, 140)
    ray = Entity(
        model='quad',
        position=(gx, -62.0, gz),
        rotation=(8, random.uniform(0, 360), 12),
        scale=(random.uniform(7.0, 16.0), 125.0),
        color=c255(135, 235, 255, 24),
        double_sided=True,
    )
    god_rays.append(ray)

def buat_terrain_dasar_laut():
    grid_n = 48
    span = 520.0
    step = span / (grid_n - 1)
    verts = []
    cols = []
    tris = []

    for ix in range(grid_n):
        for iz in range(grid_n):
            x = -span * 0.5 + ix * step
            z = -span * 0.5 + iz * step
            y = tinggi_dasar_mesh(x, z)
            verts.append(Vec3(x, y, z))

            h_norm = clamp((y + 255.0) / 220.0, 0.0, 1.0)
            cols.append(
                c255(
                    int(14 + h_norm * 46),
                    int(42 + h_norm * 76),
                    int(62 + h_norm * 68),
                    255,
                )
            )

    for ix in range(grid_n - 1):
        for iz in range(grid_n - 1):
            v0 = ix * grid_n + iz
            v1 = (ix + 1) * grid_n + iz
            v2 = (ix + 1) * grid_n + (iz + 1)
            v3 = ix * grid_n + (iz + 1)
            tris.extend([v0, v3, v1, v1, v3, v2])

    terrain_mesh = Mesh(vertices=verts, triangles=tris, colors=cols, mode='triangle')
    try:
        terrain_mesh.generate_normals()
    except Exception:
        pass
    return Entity(model=terrain_mesh, double_sided=True)

seabed_terrain = buat_terrain_dasar_laut()

random.seed(42)
vent_positions = []
for i in range(60):
    bx = random.uniform(-180, 180)
    bz = random.uniform(-180, 180)
    by = tinggi_dasar_mesh(bx, bz)
    s_base = random.uniform(3.8, 12.0)
    Entity(
        model='sphere',
        position=(bx, by + s_base * 0.25, bz),
        scale=(s_base * 1.3, s_base * random.uniform(0.7, 1.8), s_base * 1.2),
        rotation=(random.uniform(-12, 12), random.uniform(0, 360), random.uniform(-12, 12)),
        color=c255(random.randint(22, 44), random.randint(58, 88), random.randint(82, 115)),
    )
    if i < 6:
        vent_positions.append(Vec3(bx, by + 2.5, bz))

for _ in range(70):
    cx = random.uniform(-165, 165)
    cz = random.uniform(-165, 165)
    cy = tinggi_dasar_mesh(cx, cz)
    coral_col = random.choice([
        c255(30, 210, 185),
        c255(235, 110, 85),
        c255(85, 225, 145),
        c255(165, 115, 245),
    ])
    h_coral = random.uniform(3.0, 8.5)
    Entity(
        model='cube',
        position=(cx, cy + h_coral * 0.45, cz),
        rotation=(random.uniform(-16, 16), random.uniform(0, 360), random.uniform(-16, 16)),
        scale=(random.uniform(0.8, 2.0), h_coral, random.uniform(0.8, 2.0)),
        color=coral_col,
    )

for mx, mz in [(-48, 55), (48, 55), (-58, -25), (58, -25)]:
    sb_y = tinggi_dasar_mesh(mx, mz)
    tinggi_tiang = max(10.0, abs(sb_y))
    Entity(
        model='cube',
        position=(mx, sb_y * 0.5, mz),
        scale=(0.18, tinggi_tiang, 0.18),
        color=c255(160, 210, 230, 110),
    )
    for d_mark in range(40, int(abs(sb_y)) - 8, 40):
        Entity(model='sphere', position=(mx, -float(d_mark), mz), scale=1.5, color=c255(255, 185, 45, 210))

random.seed()

# =========================================================================
# KAWANAN IKAN 3D YANG BERGERAK RANDOM DI KOLOM AIR
# =========================================================================
fish_school = []
fish_colors = [
    c255(95, 225, 255, 235),
    c255(255, 165, 70, 235),
    c255(255, 220, 85, 235),
    c255(110, 245, 195, 235),
    c255(185, 165, 255, 235),
    c255(255, 115, 130, 235),
]

for _ in range(45):
    fx = random.uniform(-110, 110)
    fz = random.uniform(-110, 110)
    floor_y = tinggi_dasar_mesh(fx, fz) + 6.0
    fy = random.uniform(min(floor_y, -10.0), -6.0)
    f_col = random.choice(fish_colors)
    f_scale = random.uniform(0.75, 1.45)
    f_root = Entity(position=(fx, fy, fz))
    Entity(
        parent=f_root,
        model='sphere',
        scale=(0.38 * f_scale, 0.58 * f_scale, 1.65 * f_scale),
        color=f_col,
    )
    Entity(
        parent=f_root,
        model='cube',
        position=(0, 0.34 * f_scale, -0.1 * f_scale),
        rotation=(25, 0, 0),
        scale=(0.06 * f_scale, 0.35 * f_scale, 0.55 * f_scale),
        color=f_col,
    )
    f_tail = Entity(
        parent=f_root,
        model='cube',
        position=(0, 0, -0.92 * f_scale),
        scale=(0.07 * f_scale, 0.52 * f_scale, 0.52 * f_scale),
        color=f_col,
    )

    init_heading = random.uniform(0.0, 360.0)
    fish_school.append({
        "ent": f_root,
        "tail": f_tail,
        "heading": init_heading,
        "target_heading": (init_heading + random.uniform(-90.0, 90.0)) % 360.0,
        "vy": random.uniform(-0.8, 0.8),
        "speed": random.uniform(2.6, 5.8),
        "timer": random.uniform(1.0, 3.5),
        "phase": random.uniform(0.0, 6.28),
    })

particles = []
for _ in range(150):
    particles.append(
        Entity(
            model='sphere',
            scale=0.16,
            position=(random.uniform(-70, 70), random.uniform(-220, -2), random.uniform(-70, 70)),
            color=c255(200, 242, 255, 150),
        )
    )

vent_bubbles = []
for vp in vent_positions:
    for b_idx in range(8):
        vb = Entity(
            model='sphere',
            scale=random.uniform(0.35, 0.75),
            position=vp + Vec3(random.uniform(-1.5, 1.5), b_idx * 8.5, random.uniform(-1.5, 1.5)),
            color=c255(190, 245, 255, 140),
        )
        vent_bubbles.append((vb, vp))

# Suar target aktif
target_beacon = Entity(position=(35.0, -90.0, 55.0))
target_core = Entity(parent=target_beacon, model='sphere', scale=3.4, color=c255(0, 255, 165, 230))
target_ring_outer = Entity(parent=target_beacon, model='sphere', scale=(22.0, 0.35, 22.0), color=c255(0, 255, 175, 75))
target_ring_inner = Entity(parent=target_beacon, model='cube', scale=(12.0, 0.4, 12.0), color=c255(80, 255, 210, 95))
target_beam = Entity(parent=target_beacon, model='cube', scale=(0.65, 90.0, 0.65), y=35.0, color=c255(0, 255, 185, 65))

# Marker tambahan untuk mode semua 4 misi berurutan pada Fortran
extra_mission_markers = []
for _ in range(4):
    extra_mission_markers.append(
        Entity(model='sphere', scale=2.1, color=c255(120, 170, 200, 120), enabled=False)
    )

# =========================================================================
# MODEL 3D KAPAL SELAM RISET (DSV TRITON-2103) + LENGAN ROBOTIK MULTI-SENDI
# =========================================================================
sub_root = Entity(position=(0, 0, 0))

# Grup bodi kapal dipisah agar mode COCKPIT hanya menyembunyikan bodi,
# sementara lengan robotik & lampu sorot tetap terlihat di depan kaca
sub_body = Entity(parent=sub_root)

sub_hull_main = Entity(parent=sub_body, model='sphere', scale=(2.8, 2.5, 6.8), color=c255(245, 190, 35))
sub_hull_belly = Entity(parent=sub_body, model='cube', position=(0, -0.85, -0.2), scale=(2.1, 0.9, 4.8), color=c255(45, 58, 72))
sub_hull_stripe = Entity(parent=sub_body, model='cube', position=(0, 0.1, -0.2), scale=(2.92, 0.35, 4.5), color=c255(235, 242, 248))

sub_dome = Entity(parent=sub_body, model='sphere', position=(0, 0.05, 3.0), scale=(1.95, 1.85, 1.95), color=c255(135, 235, 255, 155))
sub_interior_console = Entity(parent=sub_body, model='cube', position=(0, -0.25, 2.7), scale=(1.1, 0.45, 0.7), color=c255(20, 32, 44))
sub_interior_glow = Entity(parent=sub_body, model='cube', position=(0, -0.02, 2.65), scale=(0.95, 0.12, 0.45), color=c255(0, 255, 200))

sub_sail = Entity(parent=sub_body, model='cube', position=(0, 1.55, -0.4), scale=(0.75, 1.35, 2.2), color=c255(245, 190, 35))
sub_strobe = Entity(parent=sub_body, model='sphere', position=(0, 2.3, -0.4), scale=0.35, color=c255(255, 70, 50))

sub_fin_l = Entity(parent=sub_body, model='cube', position=(-1.75, 0.15, 0.6), scale=(1.4, 0.14, 0.95), color=c255(225, 232, 240))
sub_fin_r = Entity(parent=sub_body, model='cube', position=(1.75, 0.15, 0.6), scale=(1.4, 0.14, 0.95), color=c255(225, 232, 240))
sub_tail_v = Entity(parent=sub_body, model='cube', position=(0, 0.35, -3.4), scale=(0.16, 2.1, 1.1), color=c255(235, 150, 30))
sub_tail_h = Entity(parent=sub_body, model='cube', position=(0, 0.0, -3.4), scale=(2.4, 0.16, 1.0), color=c255(235, 150, 30))

sub_pod_l = Entity(parent=sub_body, model='sphere', position=(-1.75, -0.25, -1.4), scale=(0.75, 0.75, 3.0), color=c255(52, 68, 86))
sub_pod_r = Entity(parent=sub_body, model='sphere', position=(1.75, -0.25, -1.4), scale=(0.75, 0.75, 3.0), color=c255(52, 68, 86))

prop_l = Entity(parent=sub_body, position=(-1.75, -0.25, -3.05))
Entity(parent=prop_l, model='cube', scale=(0.15, 1.15, 0.12), color=c255(210, 220, 230))
Entity(parent=prop_l, model='cube', scale=(1.15, 0.15, 0.12), color=c255(210, 220, 230))

prop_r = Entity(parent=sub_body, position=(1.75, -0.25, -3.05))
Entity(parent=prop_r, model='cube', scale=(0.15, 1.15, 0.12), color=c255(210, 220, 230))
Entity(parent=prop_r, model='cube', scale=(1.15, 0.15, 0.12), color=c255(210, 220, 230))

# Lampu sorot utama (tetap menyala di semua mode kamera termasuk COCKPIT)
sub_light = PointLight(parent=sub_root, position=(0, 0.2, 6.0), color=c255(185, 240, 255))
beam_l = Entity(parent=sub_root, model='cube', position=(-0.95, -0.15, 11.0), rotation=(2, -3, 0), scale=(2.6, 2.4, 16.0), color=c255(165, 242, 255, 32))
beam_r = Entity(parent=sub_root, model='cube', position=(0.95, -0.15, 11.0), rotation=(2, 3, 0), scale=(2.6, 2.4, 16.0), color=c255(165, 242, 255, 32))

# --- Tabung Penampung Sampel CTD di Haluan Kiri (mengisi 0..100%) ---
canister_mount = Entity(parent=sub_root, position=(-0.78, -0.82, 2.38))
Entity(parent=canister_mount, model='cube', position=(0, 0.56, 0), scale=(0.44, 0.12, 0.44), color=c255(58, 72, 88))
Entity(parent=canister_mount, model='cube', position=(0, -0.56, 0), scale=(0.44, 0.12, 0.44), color=c255(58, 72, 88))
Entity(parent=canister_mount, model='cube', position=(0.18, 0, -0.12), scale=(0.06, 1.12, 0.08), color=c255(165, 180, 196))
Entity(parent=canister_mount, model='cube', position=(-0.18, 0, -0.12), scale=(0.06, 1.12, 0.08), color=c255(165, 180, 196))
canister_glass = Entity(parent=canister_mount, model='sphere', scale=(0.38, 1.04, 0.38), color=c255(135, 220, 255, 72))
sample_canister_fill = Entity(
    parent=canister_mount,
    model='cube',
    position=(0, -0.45, 0),
    scale=(0.24, 0.08, 0.24),
    color=c255(0, 255, 175, 225),
)

# --- Lengan Robotik ROV Multi-Sendi (setiap pivot scale=1 agar tidak penyok) ---
arm_mount_housing = Entity(parent=sub_root, position=(0.82, -0.92, 2.25))
Entity(parent=arm_mount_housing, model='cube', position=(0, 0.12, -0.18), scale=(0.46, 0.32, 0.52), color=c255(46, 58, 72))
Entity(parent=arm_mount_housing, model='sphere', scale=(0.44, 0.40, 0.44), color=c255(68, 82, 98))
Entity(parent=arm_mount_housing, model='cube', position=(0, 0, 0.02), scale=(0.48, 0.12, 0.46), color=c255(245, 190, 35))

# Sendi 1: Bahu putar kiri-kanan (Yaw)
arm_shoulder_yaw = Entity(parent=sub_root, position=(0.82, -0.92, 2.25), rotation=(0, 18, 0))

# Sendi 2: Bahu naik-turun (Pitch) + lengan atas (panjang 1.65)
arm_shoulder_pitch = Entity(parent=arm_shoulder_yaw, rotation=(28, 0, 0))
Entity(parent=arm_shoulder_pitch, model='cube', position=(0, 0, 0.825), scale=(0.22, 0.24, 1.65), color=c255(198, 210, 224))
Entity(parent=arm_shoulder_pitch, model='cube', position=(0, 0.20, 0.58), scale=(0.10, 0.10, 1.12), color=c255(52, 66, 82))
Entity(parent=arm_shoulder_pitch, model='cube', position=(0, 0.20, 1.12), scale=(0.055, 0.055, 0.85), color=c255(225, 236, 246))
Entity(parent=arm_shoulder_pitch, model='cube', position=(0.14, 0.02, 0.825), scale=(0.045, 0.045, 1.55), color=c255(35, 42, 52))
Entity(parent=arm_shoulder_pitch, model='cube', position=(0, 0, 1.52), scale=(0.25, 0.27, 0.14), color=c255(245, 190, 35))

# Sendi 3: Siku naik-turun (Pitch) + tabung lengan bawah (panjang 1.10)
arm_elbow_pitch = Entity(parent=arm_shoulder_pitch, position=(0, 0, 1.65), rotation=(-58, 0, 0))
Entity(parent=arm_elbow_pitch, model='sphere', scale=(0.36, 0.36, 0.36), color=c255(62, 76, 92))
Entity(parent=arm_elbow_pitch, model='cube', scale=(0.40, 0.16, 0.18), color=c255(245, 145, 35))
Entity(parent=arm_elbow_pitch, model='cube', position=(0, 0, 0.55), scale=(0.19, 0.21, 1.10), color=c255(178, 192, 208))
Entity(parent=arm_elbow_pitch, model='cube', position=(0, 0, 1.04), scale=(0.23, 0.25, 0.10), color=c255(245, 190, 35))

# Sendi 4: Pergelangan teleskopik (z bergeser 1.10 -> 2.20)
arm_wrist_pivot = Entity(parent=arm_elbow_pitch, position=(0, 0, 1.10))
# Batang krom dalam memanjang mundur ke lengan bawah sehingga tidak pernah terputus
Entity(parent=arm_wrist_pivot, model='cube', position=(0, 0, -0.60), scale=(0.11, 0.11, 1.20), color=c255(225, 236, 248))
arm_sensor_led = Entity(parent=arm_wrist_pivot, model='sphere', position=(0, 0.17, 0.05), scale=0.14, color=c255(80, 195, 235))
arm_scan_beam = Entity(parent=arm_wrist_pivot, model='cube', position=(0, 0, 2.05), scale=(0.75, 0.75, 3.0), color=c255(0, 255, 205, 42), enabled=False)

# 3 cincin pindai sonar / CTD dari ujung lengan robotik
arm_scan_rings = []
for _ridx in range(3):
    ring_ent = Entity(
        parent=arm_wrist_pivot,
        model='sphere',
        position=(0, 0, 0.55),
        scale=(0.55, 0.55, 0.08),
        color=c255(0, 255, 200, 90),
        enabled=False,
    )
    arm_scan_rings.append({"ent": ring_ent, "phase": _ridx / 3.0})

# 10 partikel sampel air yang tersedot masuk ke dalam capit saat sampling
arm_sample_orbs = []
for _oidx in range(10):
    orb_ent = Entity(
        parent=arm_wrist_pivot,
        model='sphere',
        position=(0, 0, 2.0),
        scale=0.14,
        color=c255(85, 255, 215, 220),
        enabled=False,
    )
    arm_sample_orbs.append({
        "ent": orb_ent,
        "t": _oidx / 10.0,
        "x0": random.uniform(-0.85, 0.85),
        "y0": random.uniform(-0.65, 0.65),
        "z0": random.uniform(2.0, 3.5),
        "spd": random.uniform(0.85, 1.35),
    })

# Sendi 5: Pergelangan putar (Roll Z) + probe CTD + capit kiri & kanan
arm_wrist_roll = Entity(parent=arm_wrist_pivot, position=(0, 0, 0.08))
Entity(parent=arm_wrist_roll, model='cube', position=(0, 0, 0.06), scale=(0.24, 0.24, 0.22), color=c255(54, 68, 84))
Entity(parent=arm_wrist_roll, model='cube', position=(0, 0, 0.34), scale=(0.065, 0.065, 0.44), color=c255(215, 225, 236))
arm_probe_tip = Entity(parent=arm_wrist_roll, model='sphere', position=(0, 0, 0.58), scale=0.13, color=c255(0, 255, 190))
captured_orb = Entity(parent=arm_wrist_roll, model='sphere', position=(0, 0, 0.62), scale=0.34, color=c255(80, 255, 210, 235), enabled=False)

# Capit Kiri
jaw_l_pivot = Entity(parent=arm_wrist_roll, position=(-0.16, 0, 0.16), rotation=(0, -12, 0))
Entity(parent=jaw_l_pivot, model='cube', position=(-0.03, 0, 0.22), scale=(0.08, 0.12, 0.46), color=c255(72, 86, 102))
Entity(parent=jaw_l_pivot, model='cube', position=(0.05, 0, 0.50), rotation=(0, 32, 0), scale=(0.065, 0.10, 0.32), color=c255(180, 196, 212))
Entity(parent=jaw_l_pivot, model='cube', position=(0.12, 0, 0.62), scale=(0.085, 0.115, 0.085), color=c255(255, 195, 45))

# Capit Kanan
jaw_r_pivot = Entity(parent=arm_wrist_roll, position=(0.16, 0, 0.16), rotation=(0, 12, 0))
Entity(parent=jaw_r_pivot, model='cube', position=(0.03, 0, 0.22), scale=(0.08, 0.12, 0.46), color=c255(72, 86, 102))
Entity(parent=jaw_r_pivot, model='cube', position=(-0.05, 0, 0.50), rotation=(0, -32, 0), scale=(0.065, 0.10, 0.32), color=c255(180, 196, 212))
Entity(parent=jaw_r_pivot, model='cube', position=(-0.12, 0, 0.62), scale=(0.085, 0.115, 0.085), color=c255(255, 195, 45))

# Cincin gelombang hijau world-space saat 1 misi berhasil diambil
capture_ring = Entity(model='sphere', scale=1.0, color=c255(60, 255, 180, 0), enabled=False)

wake_bubbles = []
for _ in range(36):
    wb = Entity(model='sphere', scale=random.uniform(0.18, 0.45), position=(0, -500, 0), color=c255(215, 248, 255, 175))
    wake_bubbles.append({"ent": wb, "life": 0.0, "vel": Vec3(0, 0, 0)})
wake_idx = 0
anim_t = 0.0
bridge_accum = 0.0

# =========================================================================
# FUNGSI ANIMASI LENGAN ROBOTIK & EFEK SAMPLING CTD
# =========================================================================
def reset_animasi_lengan():
    arm_anim["cycle_t"] = 0.0
    arm_anim["burst_timer"] = 0.0
    arm_anim["ring_timer"] = 0.0
    arm_anim["sh_yaw"] = 18.0
    arm_anim["sh_pitch"] = 28.0
    arm_anim["el_pitch"] = -58.0
    arm_anim["wrist_z"] = 1.10
    arm_anim["wrist_roll"] = 0.0
    arm_anim["jaw_open"] = 12.0
    arm_anim["last_mode"] = "IDLE"
    arm_anim["orb_active"] = False
    arm_shoulder_yaw.rotation = Vec3(0, 18.0, 0)
    arm_shoulder_pitch.rotation = Vec3(28.0, 0, 0)
    arm_elbow_pitch.rotation = Vec3(-58.0, 0, 0)
    arm_wrist_pivot.z = 1.10
    arm_wrist_roll.rotation_z = 0.0
    jaw_l_pivot.rotation_y = -12.0
    jaw_r_pivot.rotation_y = 12.0
    arm_scan_beam.enabled = False
    captured_orb.enabled = False
    capture_ring.enabled = False
    for r in arm_scan_rings:
        r["ent"].enabled = False
    for o in arm_sample_orbs:
        o["ent"].enabled = False
    sample_canister_fill.scale_y = 0.06
    sample_canister_fill.y = -0.45 + sample_canister_fill.scale_y * 0.5

def mulai_capture_ring():
    try:
        capture_ring.position = arm_wrist_pivot.world_position
    except Exception:
        capture_ring.position = game_state["pos"]
    capture_ring.scale = 1.0
    capture_ring.color = c255(75, 255, 195, 185)
    capture_ring.enabled = True
    arm_anim["ring_timer"] = 1.0

def tentukan_mode_lengan():
    if game_state["mode"] == "COMPLETING":
        return "RETRACT_COMPLETE"
    if arm_anim["burst_timer"] > 0.0:
        return "CAPTURE_BURST"

    f_held = bool(held_keys['f'])
    if game_state["use_fortran"]:
        info = game_state["info_sample"]
        if info == 3 or (info == 4 and f_held):
            return "SAMPLING"
        if info == 2:
            return "BLOCKED_SPEED"
        if info == 4:
            return "READY"
        return "DRY_TEST" if f_held else "IDLE"

    py_z = game_state["py_zone_state"]
    if py_z == "SAMPLING" or (py_z == "READY" and f_held):
        return "SAMPLING"
    if py_z == "SPEED_WAIT":
        return "BLOCKED_SPEED"
    if py_z == "READY":
        return "READY"
    return "DRY_TEST" if f_held else "IDLE"

def update_lengan_robot(dt, rel_angle_target, dz_target):
    # Animasi cincin gelombang world-space jika sedang aktif
    if arm_anim["ring_timer"] > 0.0:
        arm_anim["ring_timer"] = max(0.0, arm_anim["ring_timer"] - dt)
        prog_r = 1.0 - arm_anim["ring_timer"]
        capture_ring.scale = 1.0 + prog_r * 22.0
        capture_ring.color = c255(75, 255, 195, int((1.0 - prog_r) * 180))
        if arm_anim["ring_timer"] <= 0.0:
            capture_ring.enabled = False

    if arm_anim["burst_timer"] > 0.0:
        arm_anim["burst_timer"] = max(0.0, arm_anim["burst_timer"] - dt)

    mode = tentukan_mode_lengan()
    if mode != arm_anim["last_mode"]:
        arm_anim["cycle_t"] = 0.0
        arm_anim["last_mode"] = mode

    arm_anim["cycle_t"] += dt
    ct = arm_anim["cycle_t"]
    blend = min(1.0, 7.5 * dt)

    # Arah relatif lengan mengikuti suar target (dibatasi agar tidak menabrak lambung)
    yaw_track = clamp(rel_angle_target * 0.45 - 6.0, -24.0, 22.0)
    pitch_bias = clamp(-dz_target * 0.8, -14.0, 12.0)

    beam_on = False
    beam_col = c255(0, 255, 205, 42)
    beam_zscale = 3.0
    show_rings = False
    show_orbs = False
    ring_col = (0, 255, 205)
    orb_visible = False
    led_col = c255(80, 195, 235)
    probe_col = c255(0, 210, 235)

    if mode == "IDLE":
        # Terlipat rapi di samping haluan dengan ayunan lembut mengikuti arus air
        t_yaw = 18.0 + math.sin(anim_t * 0.9) * 1.8
        t_sh = 28.0 + math.sin(anim_t * 1.1) * 1.5
        t_el = -58.0 + math.cos(anim_t * 1.0) * 2.0
        t_wz = 1.10
        t_roll = 0.0
        t_jaw = 12.0

    elif mode == "READY":
        # Siaga masuk zona: lengan terangkat setengah & mengarah ke target
        t_yaw = yaw_track
        t_sh = 10.0 + pitch_bias + math.sin(anim_t * 2.2) * 3.0
        t_el = -24.0 + math.cos(anim_t * 2.2) * 3.5
        t_wz = 1.48 + math.sin(anim_t * 2.0) * 0.06
        t_roll = math.sin(anim_t * 1.6) * 14.0
        t_jaw = 26.0 + math.sin(anim_t * 3.0) * 4.0
        pulse = int(160 + 95 * math.sin(anim_t * 8.0))
        led_col = c255(60, pulse, 120)
        probe_col = c255(80, 255, 145)
        show_rings = True
        ring_col = (80, 255, 145)

    elif mode == "BLOCKED_SPEED":
        # Masuk zona tapi kapal terlalu cepat: lengan bergetar peringatan
        jitter = math.sin(anim_t * 38.0) * 2.8
        t_yaw = yaw_track + jitter
        t_sh = 6.0 + math.cos(anim_t * 32.0) * 2.0
        t_el = -18.0 - jitter
        t_wz = 1.38
        t_roll = math.sin(anim_t * 24.0) * 12.0
        t_jaw = 18.0
        led_col = c255(255, int(120 + 80 * math.sin(anim_t * 12.0)), 30)
        probe_col = c255(255, 160, 50)

    elif mode == "DRY_TEST":
        # Tes gerak lengan saat F ditekan di luar zona target
        p = ct % 1.8
        sweep = math.sin(ct * 2.8)
        t_yaw = -10.0 + sweep * 14.0
        t_sh = -6.0 + math.sin(ct * 3.4) * 10.0
        t_el = 4.0 + math.cos(ct * 3.4) * 12.0
        if p < 0.65:
            t_wz = 2.05
            t_jaw = 38.0
        elif p < 1.25:
            t_wz = 2.18
            t_jaw = 6.0
        else:
            t_wz = 1.62
            t_jaw = 22.0
        t_roll = arm_anim["wrist_roll"] + 150.0 * dt
        beam_on = True
        beam_col = c255(255, 225, 95, 42)
        beam_zscale = 2.6 + math.sin(ct * 10.0) * 0.45
        show_rings = True
        ring_col = (255, 220, 100)
        led_col = c255(255, 215, 70)
        probe_col = c255(255, 235, 120)

    elif mode == "SAMPLING":
        # Siklus penuh pengambilan data CTD 4 fase
        p = ct % 1.65
        if p < 0.35:
            # Fase 1: Menjulur maksimal & membuka capit lebar
            u = p / 0.35
            t_yaw = lerp(yaw_track, -9.0, u)
            t_sh = lerp(8.0, -8.0, u) + pitch_bias * 0.4
            t_el = lerp(-20.0, 5.0, u)
            t_wz = lerp(1.55, 2.20, u)
            t_jaw = 39.0
            orb_visible = False
        elif p < 0.80:
            # Fase 2: Menyapu kolom air sambil memutar pergelangan
            u = (p - 0.35) / 0.45
            t_yaw = -9.0 + math.sin(u * math.pi * 2.0) * 8.0
            t_sh = -8.0 + math.sin(u * math.pi) * 14.0 + pitch_bias * 0.35
            t_el = 5.0 + math.cos(u * math.pi) * 10.0
            t_wz = 2.18
            t_jaw = lerp(39.0, 26.0, u)
            orb_visible = False
        elif p < 1.25:
            # Fase 3: Capit mencengkeram orb sampel data
            u = (p - 0.80) / 0.45
            t_yaw = -9.0
            t_sh = -4.0 + math.sin(u * math.pi * 4.0) * 1.8
            t_el = 2.0
            t_wz = 2.05
            t_jaw = 4.5
            orb_visible = True
        else:
            # Fase 4: Menarik sampel ke arah tabung penyimpanan kapal
            u = (p - 1.25) / 0.40
            t_yaw = lerp(-9.0, -18.0, u)
            t_sh = lerp(-4.0, 18.0, u)
            t_el = lerp(2.0, -40.0, u)
            t_wz = lerp(2.05, 1.32, u)
            t_jaw = 4.5
            orb_visible = True

        t_roll = arm_anim["wrist_roll"] + 210.0 * dt
        beam_on = True
        beam_col = c255(0, 255, 205, int(48 + 26 * math.sin(anim_t * 14.0)))
        beam_zscale = 3.2 + math.sin(anim_t * 12.0) * 0.5
        show_rings = True
        show_orbs = True
        ring_col = (0, 255, 200)
        led_col = c255(0, 255, 210)
        probe_col = c255(110, 255, 225)

    else:
        # CAPTURE_BURST atau RETRACT_COMPLETE: tarik orb hasil tangkapan ke tabung kiri
        t_yaw = -24.0
        t_sh = 20.0
        t_el = -48.0
        t_wz = 1.15
        t_roll = arm_anim["wrist_roll"] + 90.0 * dt
        t_jaw = 4.0
        orb_visible = True
        show_rings = True
        ring_col = (80, 255, 150)
        led_col = c255(95, 255, 165)
        probe_col = c255(180, 255, 210)

    # Haluskan seluruh sudut sendi lengan robotik
    arm_anim["sh_yaw"] = lerp(arm_anim["sh_yaw"], t_yaw, blend)
    arm_anim["sh_pitch"] = lerp(arm_anim["sh_pitch"], t_sh, blend)
    arm_anim["el_pitch"] = lerp(arm_anim["el_pitch"], t_el, blend)
    arm_anim["wrist_z"] = lerp(arm_anim["wrist_z"], t_wz, blend)
    arm_anim["jaw_open"] = lerp(arm_anim["jaw_open"], t_jaw, min(1.0, 12.0 * dt))
    arm_anim["wrist_roll"] = t_roll % 360.0

    arm_shoulder_yaw.rotation_y = arm_anim["sh_yaw"]
    arm_shoulder_pitch.rotation_x = arm_anim["sh_pitch"]
    arm_elbow_pitch.rotation_x = arm_anim["el_pitch"]
    arm_wrist_pivot.z = arm_anim["wrist_z"]
    arm_wrist_roll.rotation_z = arm_anim["wrist_roll"]
    jaw_l_pivot.rotation_y = -arm_anim["jaw_open"]
    jaw_r_pivot.rotation_y = arm_anim["jaw_open"]

    arm_sensor_led.color = led_col
    arm_probe_tip.color = probe_col
    arm_scan_beam.enabled = beam_on
    if beam_on:
        arm_scan_beam.color = beam_col
        arm_scan_beam.scale_z = beam_zscale
        arm_scan_beam.z = 0.55 + beam_zscale * 0.5

    captured_orb.enabled = orb_visible
    if orb_visible:
        sc_orb = 0.30 + 0.05 * math.sin(anim_t * 14.0)
        captured_orb.scale = sc_orb
        captured_orb.color = c255(95, 255, 215, 240)

    # Update cincin pindai sonar / CTD
    for r in arm_scan_rings:
        if show_rings:
            r["ent"].enabled = True
            ph = (r["phase"] + anim_t * (1.35 if mode == "SAMPLING" else 0.9)) % 1.0
            r["ent"].z = 0.58 + ph * 2.4
            sc_r = 0.35 + ph * 1.65
            r["ent"].scale = (sc_r, sc_r, 0.07)
            r["ent"].color = c255(ring_col[0], ring_col[1], ring_col[2], int((1.0 - ph) * 105))
        else:
            r["ent"].enabled = False

    # Update partikel sampel yang tersedot masuk ke dalam capit
    for o in arm_sample_orbs:
        if show_orbs:
            o["ent"].enabled = True
            o["t"] += dt * o["spd"]
            if o["t"] >= 1.0:
                o["t"] = 0.0
                o["x0"] = random.uniform(-0.90, 0.90)
                o["y0"] = random.uniform(-0.70, 0.70)
                o["z0"] = random.uniform(2.0, 3.6)
            u = o["t"]
            o["ent"].position = Vec3(
                o["x0"] * (1.0 - u),
                o["y0"] * (1.0 - u),
                o["z0"] * (1.0 - u) + 0.58 * u,
            )
            o["ent"].scale = 0.16 * (1.0 - u * 0.45)
        else:
            o["ent"].enabled = False

    # Update isi tabung sampel di sisi kiri haluan sesuai progres (0..100%)
    frac = 1.0 if mode in ("CAPTURE_BURST", "RETRACT_COMPLETE") else clamp(game_state["arm_progress"] / 100.0, 0.0, 1.0)
    fill_h = 0.06 + frac * 0.84
    sample_canister_fill.scale_y = fill_h
    sample_canister_fill.y = -0.45 + fill_h * 0.5
    if mode in ("SAMPLING", "CAPTURE_BURST", "RETRACT_COMPLETE"):
        sample_canister_fill.color = c255(40, 255, int(170 + 75 * math.sin(anim_t * 10.0)), 235)
    else:
        sample_canister_fill.color = c255(0, 220, 175, 210)

# =========================================================================
# SISTEM EFEK LEDAKAN 3D SAAT MISI GAGAL
# =========================================================================
explosion_objects = {
    "flash": None,
    "fireball": None,
    "shockwave": None,
    "debris": [],
}

def bersihkan_ledakan():
    for key_obj in ("flash", "fireball", "shockwave"):
        if explosion_objects[key_obj] is not None:
            destroy(explosion_objects[key_obj])
            explosion_objects[key_obj] = None
    for item in explosion_objects["debris"]:
        destroy(item["ent"])
    explosion_objects["debris"] = []

def mulai_ledakan(alasan):
    bersihkan_ledakan()
    mouse.locked = False
    hud_group.enabled = False
    cockpit_frame.enabled = False
    sub_root.visible = False

    game_state["mode"] = "EXPLODING"
    game_state["explosion_timer"] = 0.0
    game_state["alasan_gagal"] = alasan

    pos = Vec3(game_state["pos"].x, game_state["pos"].y, game_state["pos"].z)

    explosion_objects["flash"] = Entity(
        model='sphere', position=pos, scale=2.5, color=c255(255, 252, 210, 250)
    )
    explosion_objects["fireball"] = Entity(
        model='sphere', position=pos, scale=3.5, color=c255(255, 115, 20, 235)
    )
    explosion_objects["shockwave"] = Entity(
        model='sphere', position=pos, scale=(4.0, 0.45, 4.0), color=c255(190, 245, 255, 190)
    )

    for _ in range(30):
        is_fire = random.random() < 0.65
        col = random.choice([
            c255(255, 150, 25, 240),
            c255(255, 65, 15, 235),
            c255(255, 220, 70, 240),
        ]) if is_fire else c255(45, 55, 68, 255)
        ent = Entity(
            model='sphere' if is_fire else 'cube',
            position=pos + Vec3(random.uniform(-1.0, 1.0), random.uniform(-0.8, 0.8), random.uniform(-1.0, 1.0)),
            scale=random.uniform(0.6, 1.8) if is_fire else (
                random.uniform(0.4, 1.2), random.uniform(0.2, 0.6), random.uniform(0.5, 1.4)
            ),
            color=col,
        )
        vel = Vec3(
            random.uniform(-18.0, 18.0),
            random.uniform(-12.0, 20.0),
            random.uniform(-18.0, 18.0),
        )
        rot_spd = Vec3(
            random.uniform(-240, 240),
            random.uniform(-240, 240),
            random.uniform(-240, 240),
        )
        explosion_objects["debris"].append({
            "ent": ent, "vel": vel, "rot_spd": rot_spd, "is_fire": is_fire
        })

def mulai_animasi_selesai():
    mouse.locked = False
    game_state["mode"] = "COMPLETING"
    game_state["complete_timer"] = 0.0
    arm_anim["burst_timer"] = 1.4
    mulai_capture_ring()
    hud_alert_text.text = "SAMPEL DIAMANKAN! Lengan robotik menarik data ke tabung kapal..."
    hud_alert_text.color = color.lime

# =========================================================================
# HUD & ANTARMUKA TELEMETRI (AMAN UNTUK 16:10 LEGION 5i & 16:9)
# =========================================================================
hud_group = Entity(parent=camera.ui, enabled=False)

cockpit_frame = Entity(parent=hud_group, enabled=False)
Entity(parent=cockpit_frame, model='quad', position=(-0.60, 0.05), rotation=(0, 0, -12), scale=(0.022, 1.15), z=0.05, color=c255(18, 26, 36, 230))
Entity(parent=cockpit_frame, model='quad', position=(0.60, 0.05), rotation=(0, 0, 12), scale=(0.022, 1.15), z=0.05, color=c255(18, 26, 36, 230))
Entity(parent=cockpit_frame, model='quad', position=(0, 0.48), scale=(1.2, 0.025), z=0.05, color=c255(18, 26, 36, 230))

# Panel Kiri (-0.76 .. -0.22)
Entity(parent=hud_group, model='quad', position=(-0.49, -0.335), scale=(0.54, 0.215), z=0.05, color=c255(8, 22, 36, 205))
hud_status_title = Text(parent=hud_group, text="[ SENSOR CTD & INTEGRITAS ]", position=(-0.74, -0.240), origin=(-0.5, 0.5), scale=0.66, z=-0.05, color=color.lime)
hud_status_text = Text(parent=hud_group, text="", position=(-0.74, -0.273), origin=(-0.5, 0.5), scale=0.58, z=-0.05, color=color.white)

# Panel Kanan (+0.22 .. +0.76)
Entity(parent=hud_group, model='quad', position=(0.49, -0.335), scale=(0.54, 0.215), z=0.05, color=c255(8, 22, 36, 205))
hud_ctrl_title = Text(parent=hud_group, text="[ TELEMETRI 3D & GAYA APUNG ]", position=(0.24, -0.240), origin=(-0.5, 0.5), scale=0.66, z=-0.05, color=color.lime)
hud_ctrl_text = Text(parent=hud_group, text="", position=(0.24, -0.273), origin=(-0.5, 0.5), scale=0.58, z=-0.05, color=color.white)

# Panel Atas (-0.72 .. +0.72)
Entity(parent=hud_group, model='quad', position=(0, 0.438), scale=(1.44, 0.088), z=0.05, color=c255(8, 22, 36, 198))
hud_nav_text = Text(parent=hud_group, text="", position=(-0.69, 0.470), origin=(-0.5, 0.5), scale=0.66, z=-0.05, color=color.cyan)
hud_alert_text = Text(parent=hud_group, text="", position=(-0.69, 0.430), origin=(-0.5, 0.5), scale=0.62, z=-0.05, color=color.yellow)

def aktifkan_rem_berhenti():
    if game_state["mode"] == "PLAYING":
        game_state["auto_stop"] = True

stop_hud_btn = Button(
    parent=hud_group,
    text="REM & HOVER [SPASI]",
    position=(0, -0.382),
    scale=(0.38, 0.056),
    z=-0.05,
    color=color.red,
    text_color=color.white,
    on_click=aktifkan_rem_berhenti,
)

hud_keys_bar = Text(
    parent=hud_group,
    text="W/S: Maju/Mundur | A/D: Belok | E: Menyelam | C: Naik | SPASI: Hover | F: Gerak Lengan & Sampel CTD | Klik Kanan: Kamera | V: Mode | ESC: Bebas Mouse",
    position=(0, -0.472),
    origin=(0, 0),
    scale=0.51,
    z=-0.05,
    color=color.light_gray,
)

# =========================================================================
# UI MAIN MENU (PILIH AREA + PILIH MISI) & PANEL AKHIR MISI
# =========================================================================
menu_panel = Entity(parent=camera.ui)
Entity(parent=menu_panel, model='quad', scale=(1.38, 0.90), z=0.1, color=c255(8, 20, 38, 238))

Text(parent=menu_panel, text="OCEAN SURVIVAL: SUBMARINE ADVENTURE (3D)", position=(0, 0.39), origin=(0, 0), scale=1.06, z=-0.05, color=color.cyan)
Text(parent=menu_panel, text="Simulasi Eksplorasi Laut Dalam 3D & Kesetimbangan Apung (OS2103)", position=(0, 0.338), origin=(0, 0), scale=0.68, z=-0.05, color=color.light_gray)

engine_badge = Text(
    parent=menu_panel,
    text="",
    position=(0, 0.290),
    origin=(0, 0),
    scale=0.61,
    z=-0.05,
    color=color.lime if USE_FORTRAN_STARTUP else color.orange,
)

selected_profile_label = Text(parent=menu_panel, text="", position=(-0.63, 0.232), origin=(-0.5, 0.5), scale=0.70, z=-0.05, color=color.lime)
data_source_label = Text(parent=menu_panel, text="", position=(-0.63, 0.192), origin=(-0.5, 0.5), scale=0.58, z=-0.05, color=color.light_gray)

selected_mission_label = Text(parent=menu_panel, text="", position=(-0.63, 0.048), origin=(-0.5, 0.5), scale=0.70, z=-0.05, color=color.cyan)
desc_profile_label = Text(parent=menu_panel, text="", position=(-0.63, 0.008), origin=(-0.5, 0.5), scale=0.57, z=-0.05, color=color.white)

def baca_teks_badge_engine():
    if not game_state["use_fortran"]:
        return "ENGINE AKTIF: PYTHON FALLBACK (.exe Fortran tidak ditemukan)"
    mp = game_state["misi_pilihan"]
    mode_txt = "Semua 4 Misi Berurutan" if mp == 0 else f"Misi {mp}: {MISI_SHORT_FORTRAN[mp]}"
    return f"ENGINE AKTIF: FORTRAN ({game_state['fortran_exe_name']}) | {mode_txt}"

def teks_sumber(pid):
    if game_state["use_fortran"]:
        if len(WOA_RAW_ADA) == 3:
            if pid in PROFIL_CSV_FORTRAN:
                return f"Data Fortran: 3/3 CSV WOA23 siap + cache ctd_map{pid}.csv (diverifikasi saat mulai)"
            return "Data Fortran: 3/3 CSV WOA23 ditemukan (akan diekstrak saat mulai)"
        if pid in PROFIL_CSV_FORTRAN:
            return f"Data Fortran: memakai cache ctd_map{pid}.csv (CSV WOA23 asli kurang: {len(WOA_RAW_HILANG)})"
        return f"Data Fortran: CSV WOA23 belum lengkap ({len(WOA_RAW_ADA)}/3) -> risiko pakai data cadangan"
    if pid in PROFIL_WOA:
        return "Sumber data: World Ocean Atlas 2023 (1991-2020)"
    return "Sumber data: profil ilustratif (semi-sintetis)"

def teks_deskripsi_misi(pid, mid):
    if game_state["use_fortran"]:
        if mid == 0:
            return "Urutan otomatis: Termoklin -> Haloklin -> Oksiklin -> Sumbu SOFAR (target dari data WOA23)"
        return f"Langsung menuju {MISI_NAMES_FORTRAN[mid]} dan misi selesai begitu sampel mencapai 100%"
    if mid == 0:
        return OCEAN_PROFILES[pid]["deskripsi"]
    return f"Mode Python Fallback: {MISI_NAMES_FORTRAN[mid]}"

map_buttons = {}
mission_buttons = {}

MAP_BTN_ACTIVE = {
    1: (color.azure, color.white),
    2: (color.orange, color.black),
    3: (c255(20, 168, 155), color.white),
}
BTN_INACTIVE = (c255(36, 52, 70), color.light_gray)
MISSION_BTN_ACTIVE = (c255(0, 210, 175), color.black)

def perbarui_warna_tombol():
    for pid, btn in map_buttons.items():
        if pid == game_state["profil_id"]:
            btn.color, btn.text_color = MAP_BTN_ACTIVE[pid]
        else:
            btn.color, btn.text_color = BTN_INACTIVE
    for mid, btn in mission_buttons.items():
        if mid == game_state["misi_pilihan"]:
            btn.color, btn.text_color = MISSION_BTN_ACTIVE
        else:
            btn.color, btn.text_color = BTN_INACTIVE

def perbarui_teks_menu():
    pid = game_state["profil_id"]
    mid = game_state["misi_pilihan"]
    selected_profile_label.text = f"Area Terpilih : [{pid}] {OCEAN_PROFILES[pid]['nama']}"
    data_source_label.text = teks_sumber(pid)
    selected_mission_label.text = f"Misi Terpilih : [{mid}] {MISI_NAMES_FORTRAN[mid]}"
    desc_profile_label.text = teks_deskripsi_misi(pid, mid)
    engine_badge.text = baca_teks_badge_engine()
    engine_badge.color = color.lime if game_state["use_fortran"] else color.orange
    perbarui_warna_tombol()

def pilih_profil(pid):
    game_state["profil_id"] = pid
    perbarui_teks_menu()

def pilih_misi(mid):
    game_state["misi_pilihan"] = mid
    perbarui_teks_menu()

# Baris Tombol 1: Pilih Area Perairan
map_buttons[1] = Button(parent=menu_panel, text="1. Palung Mariana", position=(-0.41, 0.118), scale=(0.38, 0.062), z=-0.05, on_click=Func(pilih_profil, 1))
map_buttons[2] = Button(parent=menu_panel, text="2. Laut Merah", position=(0.0, 0.118), scale=(0.38, 0.062), z=-0.05, on_click=Func(pilih_profil, 2))
map_buttons[3] = Button(parent=menu_panel, text="3. Fjord Norwegia", position=(0.41, 0.118), scale=(0.38, 0.062), z=-0.05, on_click=Func(pilih_profil, 3))

# Baris Tombol 2: Pilih Misi (0=Semua 1-4, 1..4=Misi Tunggal)
mission_specs = [
    (0, "0. Semua",     -0.524),
    (1, "1. Termoklin", -0.262),
    (2, "2. Haloklin",   0.000),
    (3, "3. Oksiklin",   0.262),
    (4, "4. SOFAR",      0.524),
]
for _mid, _lbl, _mx in mission_specs:
    mission_buttons[_mid] = Button(
        parent=menu_panel,
        text=_lbl,
        position=(_mx, -0.068),
        scale=(0.244, 0.062),
        z=-0.05,
        on_click=Func(pilih_misi, _mid),
    )

perbarui_teks_menu()

Text(
    parent=menu_panel,
    text="Target kedalaman dihitung otomatis dari gradien CTD / sumbu SOFAR (cepat rambat bunyi min).",
    position=(-0.63, -0.150),
    origin=(-0.5, 0.5),
    scale=0.60,
    z=-0.05,
    color=color.white,
)
Text(
    parent=menu_panel,
    text="Misi: Arahkan kapal ke suar hijau (E: Menyelam, C: Naik), tekan [SPASI] untuk rem/hover,\nlalu tahan [F] di dalam zona agar lengan robotik mengambil sampel CTD hingga 100%.",
    position=(-0.63, -0.212),
    origin=(-0.5, 0.5),
    scale=0.58,
    z=-0.05,
    color=color.yellow,
)

end_panel = Entity(parent=camera.ui, enabled=False)
Entity(parent=end_panel, model='quad', scale=(1.24, 0.86), z=0.1, color=c255(10, 22, 36, 245))
end_title = Text(parent=end_panel, text="", position=(0, 0.35), origin=(0, 0), scale=1.08, z=-0.05, color=color.cyan)
end_summary = Text(parent=end_panel, text="", position=(-0.56, 0.28), origin=(-0.5, 0.5), scale=0.60, z=-0.05, color=color.white)

# =========================================================================
# SINKRONISASI STATE FORTRAN & PERGANTIAN MODE
# =========================================================================
def pulihkan_lampu_kapal():
    sub_light.color = c255(185, 240, 255)
    beam_l.visible = True
    beam_r.visible = True
    ambient_light.color = c255(65, 105, 135)

def terapkan_state_fortran(st, snap=False):
    prev_selesai = game_state["misi_selesai"]
    mp = st.get("misi_pilihan", 0)
    game_state["misi_pilihan_aktif"] = mp
    game_state["efek_kode"] = st["efek_kode"]
    game_state["misi_aktif"] = st["misi_aktif"]
    game_state["misi_selesai"] = st["misi_selesai"]
    game_state["info_sample"] = st["info_sample"]
    game_state["missions"] = st["missions"]

    new_pos = Vec3(st["pos_x"], st["pos_y"], st["pos_z"])
    game_state["target_render_pos"] = new_pos
    game_state["target_render_yaw"] = st["yaw"]
    if snap:
        game_state["pos"] = Vec3(new_pos.x, new_pos.y, new_pos.z)
        game_state["yaw"] = st["yaw"]

    game_state["vel"] = Vec3(st["vel_x"], st["vel_y"], st["vel_z"])
    game_state["depth"] = st["kedalaman"]
    game_state["dasar_laut"] = st["dasar_laut"]
    game_state["tekanan_bar"] = st["tekanan_bar"]
    game_state["cahaya"] = st["cahaya"]
    game_state["massa_ballast"] = st["ballast"]
    game_state["fnet_z"] = st["gaya_net"]
    game_state["suhu"] = st["suhu"]
    game_state["salinitas"] = st["salinitas"]
    game_state["rho"] = st["densitas"]
    game_state["oksigen_air"] = st["oksigen_air"]
    game_state["cepat_bunyi"] = st["cepat_bunyi"]
    game_state["hull"] = st["hull"]
    game_state["oksigen"] = st["udara"]
    game_state["baterai"] = st["baterai"]
    game_state["termal"] = st["termal"]
    game_state["waktu"] = st["waktu"]

    fb = st["densitas"] * G * game_state["vol_kapal"]
    w = (game_state["massa_kosong"] + st["ballast"]) * G
    game_state["fb"] = fb
    game_state["w"] = w

    vy = st["vel_y"]
    if game_state["auto_stop"] and abs(vy) < 0.25:
        game_state["kondisi_vertikal"] = "HOVER (STOP)"
    elif vy > 0.15 or st["gaya_net"] > 120.0:
        game_state["kondisi_vertikal"] = "ASCENDING"
    elif vy < -0.15 or st["gaya_net"] < -120.0:
        game_state["kondisi_vertikal"] = "DESCENDING"
    else:
        game_state["kondisi_vertikal"] = "NEUTRAL"

    # Picu animasi burst & tarik lengan ketika satu misi baru selesai
    if not snap and st["misi_selesai"] > prev_selesai:
        arm_anim["burst_timer"] = 1.15
        mulai_capture_ring()

    for m in st["missions"]:
        idx = m["id"] - 1
        marker = extra_mission_markers[idx]
        marker.position = Vec3(m["tx"], m["ty"], m["tz"])
        if m["status"] == 2:
            if m["id"] not in game_state["recorded_missions"]:
                game_state["recorded_missions"][m["id"]] = {
                    "depth": st["kedalaman"],
                    "T": st["suhu"],
                    "S": st["salinitas"],
                    "rho": st["densitas"],
                    "O2": st["oksigen_air"],
                    "c": st["cepat_bunyi"],
                    "waktu": st["waktu"],
                }
            if mp > 0 and m["id"] == mp:
                game_state["misi_label"] = f"Misi Pilihan [{mp}]: {MISI_NAMES_FORTRAN[mp]}"
            marker.enabled = True
            marker.scale = 1.6
            marker.color = c255(80, 255, 130, 175)
        elif m["status"] == 1:
            marker.enabled = False
            game_state["target_pos"] = Vec3(m["tx"], m["ty"], m["tz"])
            game_state["target_depth"] = max(0.0, -m["ty"])
            game_state["arm_progress"] = m["progres"]
            if mp > 0:
                game_state["misi_label"] = f"Misi Pilihan [{m['id']}]: {MISI_NAMES_FORTRAN[m['id']]}"
            else:
                game_state["misi_label"] = f"Misi {m['id']}/4: {MISI_NAMES_FORTRAN[m['id']]}"
            target_beacon.position = game_state["target_pos"]
            target_beacon.enabled = True
        else:
            # Sembunyikan marker misi yang tidak dipilih pada mode misi tunggal
            if mp > 0 and m["id"] != mp:
                marker.enabled = False
            else:
                marker.enabled = True
                marker.scale = 1.9
                marker.color = c255(135, 180, 210, 95)

    if st["misi_aktif"] == 0:
        target_beacon.enabled = False
        game_state["arm_progress"] = 100.0
        if mp == 0:
            game_state["misi_label"] = "Semua 4 Misi Selesai"

def mulai_misi():
    global bridge_accum
    bersihkan_ledakan()
    pulihkan_lampu_kapal()
    reset_animasi_lengan()
    bridge_accum = 0.0

    pid = game_state["profil_id"]
    id_misi = game_state["misi_pilihan"]
    pinfo = OCEAN_PROFILES[pid]
    seed_baru = random.randint(100, 999999)

    game_state.update({
        "seed": seed_baru,
        "exe_lama_warning": False,
        "misi_pilihan_aktif": id_misi,
        "nama_profil": pinfo["nama"],
        "profil_data": pinfo["data"],
        "arus_x": pinfo["arus_x"],
        "arus_z": pinfo["arus_z"],
        "surface_col": pinfo["surface_col"],
        "deep_col": pinfo["deep_col"],
        "camera_mode": "EXT_WIDE",
        "cam_dist": 28.0,
        "cam_orbit_yaw": 0.0,
        "cam_orbit_pitch": 16.0,
        "smooth_cam_yaw": 0.0,
        "smooth_cam_pitch": 16.0,
        "ignore_mouse_delta": False,
        "auto_stop": False,
        "pitch": 0.0,
        "roll": 0.0,
        "yaw_rate": 0.0,
        "hull": 100.0,
        "oksigen": 100.0,
        "baterai": 100.0,
        "termal": 100.0,
        "cahaya": 1.0,
        "waktu": 0.0,
        "arm_progress": 0.0,
        "py_zone_state": "OUT",
        "misi_aktif": id_misi if id_misi > 0 else 1,
        "misi_selesai": 0,
        "info_sample": 0,
        "recorded_missions": {},
        "efek_kode": 0,
        "explosion_timer": 0.0,
        "complete_timer": 0.0,
        "status_akhir": "",
        "alasan_gagal": "",
        "skor": 0.0,
    })

    # Coba jalankan otak Fortran bila tersedia
    if bridge is not None and USE_FORTRAN_STARTUP:
        st0 = bridge.reset(pid, seed_baru, id_misi)
        if st0 is not None:
            game_state["use_fortran"] = True
            game_state["max_bar"] = FORTRAN_MAX_BAR
            cek_file_woa_fortran()
            status_woa = baca_status_woa_fortran()
            game_state["sumber_data"] = status_woa if status_woa else teks_sumber(pid)
            terapkan_state_fortran(st0, snap=True)

            if id_misi > 0 and st0["misi_pilihan"] != id_misi:
                game_state["exe_lama_warning"] = True
                print(
                    f"[PERINGATAN] {FORTRAN_EXE_NAME} belum mendukung fitur pilih misi "
                    f"(state.txt={st0['state_lines']} baris). Rebuild PDOKBRAINGAME.f90 terbaru "
                    f"agar pilihan Misi {id_misi} aktif."
                )
            else:
                print(
                    f"[ENGINE] Reset sukses | Map={pid} | Misi={st0['misi_pilihan']} | "
                    f"Sumber={game_state['sumber_data']}"
                )
        else:
            print(f"[ENGINE] Gagal menjalankan {FORTRAN_EXE_NAME} ({bridge.last_error}) -> fallback Python.")
            game_state["use_fortran"] = False
            game_state["max_bar"] = PYTHON_MAX_BAR
    else:
        game_state["use_fortran"] = False
        game_state["max_bar"] = PYTHON_MAX_BAR

    if not game_state["use_fortran"]:
        # Inisialisasi untuk mode Python Fallback (ikut mendukung pilih misi 0..4)
        t0, s0 = interpolasi_linear(pinfo["data"], 0.0)
        o0 = interpolasi_1d(pinfo["oksigen_fallback"], 0.0)
        rho0 = hitung_densitas(t0, s0)
        init_ballast = clamp(
            rho0 * game_state["vol_kapal"] - game_state["massa_kosong"] - 30.0,
            0.0,
            game_state["max_ballast"],
        )

        t_depth, label = cari_target_python(pinfo, id_misi)
        tx = random.choice([-45.0, 45.0])
        tz = random.uniform(60.0, 90.0)
        seabed_at_target = abs(tinggi_dasar_mesh(tx, tz))
        t_depth = clamp(t_depth, 10.0, max(15.0, seabed_at_target - 12.0))

        for mk in extra_mission_markers:
            mk.enabled = False
        target_beacon.enabled = True

        game_state.update({
            "sumber_data": teks_sumber(pid),
            "misi_label": label,
            "misi_pilihan_aktif": id_misi,
            "pos": Vec3(0.0, 0.0, 0.0),
            "target_render_pos": Vec3(0.0, 0.0, 0.0),
            "vel": Vec3(0.0, 0.0, 0.0),
            "yaw": 0.0,
            "target_render_yaw": 0.0,
            "depth": 0.0,
            "dasar_laut": abs(tinggi_dasar_mesh(0.0, 0.0)),
            "massa_ballast": init_ballast,
            "suhu": t0,
            "salinitas": s0,
            "rho": rho0,
            "oksigen_air": o0,
            "cepat_bunyi": hitung_bunyi_mackenzie(t0, s0, 0.0),
            "target_depth": t_depth,
            "target_pos": Vec3(tx, -t_depth, tz),
        })
        target_beacon.position = game_state["target_pos"]

    game_state["mode"] = "PLAYING"
    sub_root.visible = True
    sub_body.visible = True
    sub_root.position = game_state["pos"]
    sub_root.rotation = Vec3(0, game_state["yaw"], 0)

    mouse.locked = False
    menu_panel.enabled = False
    end_panel.enabled = False
    hud_group.enabled = True
    atur_kamera()

def kembali_ke_menu():
    bersihkan_ledakan()
    pulihkan_lampu_kapal()
    reset_animasi_lengan()
    mouse.locked = False
    end_panel.enabled = False
    hud_group.enabled = False
    menu_panel.enabled = True
    sub_root.visible = True
    sub_body.visible = True
    for mk in extra_mission_markers:
        mk.enabled = False
    target_beacon.enabled = True
    perbarui_teks_menu()
    game_state["mode"] = "MENU"

Button(parent=menu_panel, text="MULAI MISI PENYELAMAN 3D", position=(0, -0.340), scale=(0.50, 0.08), z=-0.05, color=color.lime, text_color=color.black, on_click=mulai_misi)
Button(parent=end_panel, text="KEMBALI KE MENU UTAMA", position=(0, -0.32), scale=(0.45, 0.08), z=-0.05, color=color.azure, text_color=color.white, on_click=kembali_ke_menu)

def atur_kamera():
    cmode = game_state["camera_mode"]
    if cmode == "COCKPIT":
        # Sembunyikan bodi kapal saja agar lengan robotik & lampu sorot tetap tampak
        sub_body.visible = False
        cockpit_frame.enabled = True
        game_state["cam_orbit_yaw"] = 0.0
        game_state["cam_orbit_pitch"] = 0.0
        game_state["smooth_cam_yaw"] = 0.0
        game_state["smooth_cam_pitch"] = 0.0
    elif cmode == "EXT_CLOSE":
        sub_body.visible = True
        cockpit_frame.enabled = False
        game_state["cam_dist"] = 15.0
    else:
        sub_body.visible = True
        cockpit_frame.enabled = False
        game_state["cam_dist"] = 28.0

def input(key):
    if key == 'escape':
        mouse.locked = False
        return

    if game_state["mode"] != "PLAYING":
        return

    if key == 'right mouse down':
        mouse.locked = True
        game_state["ignore_mouse_delta"] = True
    elif key == 'right mouse up':
        mouse.locked = False
        game_state["ignore_mouse_delta"] = False
    elif key in ('t', 'middle mouse down'):
        game_state["cam_orbit_yaw"] = 0.0
        game_state["cam_orbit_pitch"] = 16.0 if game_state["camera_mode"] != "COCKPIT" else 0.0
    elif key == 'v':
        urutan = ["EXT_WIDE", "EXT_CLOSE", "COCKPIT"]
        idx = (urutan.index(game_state["camera_mode"]) + 1) % len(urutan)
        game_state["camera_mode"] = urutan[idx]
        atur_kamera()
    elif key in ('z', 'scroll up'):
        game_state["cam_dist"] = max(10.0, game_state["cam_dist"] - 2.5)
    elif key in ('x', 'scroll down'):
        game_state["cam_dist"] = min(54.0, game_state["cam_dist"] + 2.5)
    elif key == 'space':
        game_state["auto_stop"] = True
    elif key == 'e':
        game_state["auto_stop"] = False
        if not game_state["use_fortran"]:
            game_state["massa_ballast"] = min(game_state["max_ballast"], game_state["massa_ballast"] + 25.0)
    elif key == 'c':
        game_state["auto_stop"] = False
        if not game_state["use_fortran"]:
            game_state["massa_ballast"] = max(0.0, game_state["massa_ballast"] - 25.0)

def update_ikan_random(dt):
    for fish in fish_school:
        fish["timer"] -= dt
        if fish["timer"] <= 0.0:
            fish["target_heading"] = (fish["heading"] + random.uniform(-145.0, 145.0)) % 360.0
            fish["vy"] = random.uniform(-1.1, 1.1)
            fish["speed"] = random.uniform(2.6, 6.2)
            fish["timer"] = random.uniform(1.2, 3.8)

        ent = fish["ent"]
        floor_y = tinggi_dasar_mesh(ent.x, ent.z) + 5.0
        if ent.y > -4.0:
            fish["vy"] = -abs(fish["vy"]) - 0.5
        elif ent.y < floor_y:
            fish["vy"] = abs(fish["vy"]) + 0.6

        if abs(ent.x) > 165.0 or abs(ent.z) > 165.0:
            fish["target_heading"] = math.degrees(math.atan2(-ent.x, -ent.z)) % 360.0

        diff_ang = (fish["target_heading"] - fish["heading"] + 540.0) % 360.0 - 180.0
        fish["heading"] = (fish["heading"] + diff_ang * min(1.0, 2.4 * dt)) % 360.0

        h_rad = math.radians(fish["heading"])
        ent.x += math.sin(h_rad) * fish["speed"] * dt
        ent.z += math.cos(h_rad) * fish["speed"] * dt
        ent.y = max(floor_y - 1.5, min(-2.5, ent.y + fish["vy"] * dt))

        pitch_fish = clamp(-fish["vy"] * 14.0, -25.0, 25.0)
        ent.rotation = Vec3(pitch_fish, fish["heading"], 0.0)
        fish["tail"].rotation_y = math.sin(anim_t * 11.0 + fish["phase"]) * 28.0

def _update_kamera_dan_lingkungan(dt, forward_vec, depth):
    if held_keys['right mouse']:
        if game_state["ignore_mouse_delta"]:
            game_state["ignore_mouse_delta"] = False
        else:
            game_state["cam_orbit_yaw"] = (game_state["cam_orbit_yaw"] + mouse.velocity[0] * 140.0) % 360.0
            p_lim = (-60.0, 60.0) if game_state["camera_mode"] == "COCKPIT" else (-70.0, 75.0)
            game_state["cam_orbit_pitch"] = clamp(
                game_state["cam_orbit_pitch"] - mouse.velocity[1] * 110.0, p_lim[0], p_lim[1]
            )

    if game_state["camera_mode"] == "COCKPIT":
        game_state["smooth_cam_yaw"] = lerp(game_state["smooth_cam_yaw"], game_state["cam_orbit_yaw"], min(1.0, 12.0 * dt))
        game_state["smooth_cam_pitch"] = lerp(game_state["smooth_cam_pitch"], game_state["cam_orbit_pitch"], min(1.0, 12.0 * dt))
        camera.position = game_state["pos"] + forward_vec * 2.4 + Vec3(0, 0.35, 0)
        camera.rotation = Vec3(
            game_state["pitch"] + game_state["smooth_cam_pitch"],
            game_state["yaw"] + game_state["smooth_cam_yaw"],
            0.0,
        )
    else:
        target_total_yaw = (game_state["yaw"] + game_state["cam_orbit_yaw"]) % 360.0
        yaw_diff = (target_total_yaw - game_state["smooth_cam_yaw"] + 540.0) % 360.0 - 180.0
        game_state["smooth_cam_yaw"] = (game_state["smooth_cam_yaw"] + yaw_diff * min(1.0, 10.0 * dt)) % 360.0
        game_state["smooth_cam_pitch"] = lerp(game_state["smooth_cam_pitch"], game_state["cam_orbit_pitch"], min(1.0, 10.0 * dt))

        yaw_rad = math.radians(game_state["smooth_cam_yaw"])
        pitch_rad = math.radians(game_state["smooth_cam_pitch"])
        cam_flat_fwd = Vec3(math.sin(yaw_rad), 0, math.cos(yaw_rad))
        horiz_dist = game_state["cam_dist"] * math.cos(pitch_rad)
        vert_offset = game_state["cam_dist"] * math.sin(pitch_rad)

        desired_cam_pos = game_state["pos"] - cam_flat_fwd * horiz_dist + Vec3(0, vert_offset, 0)
        cam_floor = tinggi_dasar_mesh(desired_cam_pos.x, desired_cam_pos.z) + 2.5
        desired_cam_pos.y = clamp(desired_cam_pos.y, cam_floor, -0.5)
        camera.position = desired_cam_pos
        camera.look_at(game_state["pos"] + Vec3(0, 0.5, 0))

    d_ratio = clamp(depth / 220.0, 0.0, 1.0)
    sc = game_state["surface_col"]
    dc = game_state["deep_col"]
    cur_r = sc[0] + (dc[0] - sc[0]) * d_ratio
    cur_g = sc[1] + (dc[1] - sc[1]) * d_ratio
    cur_b = sc[2] + (dc[2] - sc[2]) * d_ratio
    bg_col = c255(cur_r, cur_g, cur_b)
    window.color = bg_col
    scene.fog_color = bg_col
    cahaya_f = game_state["cahaya"] if game_state["use_fortran"] else (1.0 - d_ratio * 0.75)
    sun_light.color = c255(
        170 * clamp(cahaya_f, 0.12, 1.0),
        225 * clamp(cahaya_f, 0.12, 1.0),
        250 * clamp(cahaya_f, 0.18, 1.0),
    )

def update():
    global wake_idx, anim_t, bridge_accum
    dt = min(time.dt, 0.05)
    anim_t += dt

    sea_surface_main.y = 0.3 + math.sin(anim_t * 1.4) * 0.25
    for idx_r, ray in enumerate(god_rays):
        ray.rotation_z = 12.0 + math.sin(anim_t * 0.6 + idx_r) * 2.5

    for vb, vp in vent_bubbles:
        vb.y += 4.2 * dt
        vb.x += math.sin(anim_t * 2.0 + vb.y * 0.2) * 0.8 * dt
        if vb.y > vp.y + 75.0:
            vb.position = vp + Vec3(random.uniform(-1.2, 1.2), 0.5, random.uniform(-1.2, 1.2))

    update_ikan_random(dt)

    # =====================================================================
    # ANIMASI LEDAKAN 3D SEBELUM PANEL MISI GAGAL MUNCUL
    # =====================================================================
    if game_state["mode"] == "EXPLODING":
        game_state["explosion_timer"] += dt
        durasi_ledakan = 2.2
        prog = clamp(game_state["explosion_timer"] / durasi_ledakan, 0.0, 1.0)

        if explosion_objects["flash"] is not None:
            explosion_objects["flash"].scale = 2.5 + prog * 18.0
            explosion_objects["flash"].color = c255(255, 250, 200, int(max(0.0, (1.0 - prog * 2.4)) * 255))

        if explosion_objects["fireball"] is not None:
            explosion_objects["fireball"].scale = 3.5 + prog * 26.0
            r_col = int(255 * (1.0 - prog * 0.45))
            g_col = int(130 * max(0.0, 1.0 - prog * 1.3))
            b_col = int(25 * max(0.0, 1.0 - prog * 1.5))
            alpha_fire = int(max(0.0, (1.0 - prog * 0.95)) * 240)
            explosion_objects["fireball"].color = c255(r_col, g_col, b_col, alpha_fire)

        if explosion_objects["shockwave"] is not None:
            s_wave = 4.0 + prog * 48.0
            explosion_objects["shockwave"].scale = (s_wave, 0.45, s_wave)
            explosion_objects["shockwave"].color = c255(190, 245, 255, int(max(0.0, (1.0 - prog)) * 185))

        for item in explosion_objects["debris"]:
            item["ent"].position += item["vel"] * dt
            item["vel"] *= (1.0 - 1.6 * dt)
            item["ent"].rotation += item["rot_spd"] * dt
            if item["is_fire"]:
                item["ent"].scale *= (1.0 - 0.55 * dt)

        shake_mag = max(0.0, (1.0 - prog) * 1.35)
        shake_vec = Vec3(
            random.uniform(-shake_mag, shake_mag),
            random.uniform(-shake_mag, shake_mag),
            random.uniform(-shake_mag, shake_mag),
        )
        cam_back_pos = game_state["pos"] + Vec3(0, 8.0 + prog * 6.0, -(26.0 + prog * 12.0)) + shake_vec
        cam_floor = tinggi_dasar_mesh(cam_back_pos.x, cam_back_pos.z) + 2.5
        cam_back_pos.y = clamp(cam_back_pos.y, cam_floor, -0.5)
        camera.position = cam_back_pos
        camera.look_at(game_state["pos"])

        if game_state["explosion_timer"] >= durasi_ledakan:
            bersihkan_ledakan()
            selesai_misi(sukses=False, alasan=game_state["alasan_gagal"])
        return

    # =====================================================================
    # ANIMASI PENARIKAN SAMPEL TERAKHIR SEBELUM PANEL SKOR MUNCUL
    # =====================================================================
    if game_state["mode"] == "COMPLETING":
        game_state["complete_timer"] += dt
        rad = math.radians(game_state["yaw"])
        fwd_vec = Vec3(math.sin(rad), 0, math.cos(rad))
        depth = max(0.0, -game_state["pos"].y)
        prop_l.rotation_z += 90.0 * dt
        prop_r.rotation_z -= 90.0 * dt
        sub_strobe.visible = (int(anim_t * 6) % 2 == 0)
        update_lengan_robot(dt, 0.0, 0.0)
        _update_kamera_dan_lingkungan(dt, fwd_vec, depth)
        if game_state["complete_timer"] >= 1.4:
            selesai_misi(sukses=True)
        return

    if game_state["mode"] != "PLAYING":
        cx = math.sin(anim_t * 0.25) * 42.0
        cz = math.cos(anim_t * 0.25) * 42.0
        cy = max(-55.0, tinggi_dasar_mesh(cx, cz) + 12.0)
        camera.position = Vec3(cx, cy, cz)
        camera.look_at(Vec3(0, -75, 0))
        return

    if held_keys['w'] or held_keys['s'] or held_keys['e'] or held_keys['c']:
        game_state["auto_stop"] = False
    if held_keys['space']:
        game_state["auto_stop"] = True

    thrust_in = (1.0 if held_keys['w'] else 0.0) - (1.0 if held_keys['s'] else 0.0)
    belok_in = (1.0 if held_keys['d'] else 0.0) - (1.0 if held_keys['a'] else 0.0)
    pompa_in = (1.0 if held_keys['e'] else 0.0) - (1.0 if held_keys['c'] else 0.0)
    hover_in = 1 if game_state["auto_stop"] else 0
    sample_in = 1 if held_keys['f'] else 0
    throttle_power = 0.0 if game_state["auto_stop"] else thrust_in

    # =====================================================================
    # CABANG 1: OTAK FORTRAN
    # =====================================================================
    if game_state["use_fortran"] and bridge is not None:
        bridge_accum += dt
        steps = 0
        while bridge_accum >= FORTRAN_STEP_DT and steps < 2:
            bridge_accum -= FORTRAN_STEP_DT
            steps += 1
            st = bridge.step(
                game_state["profil_id"],
                game_state["seed"],
                game_state["misi_pilihan_aktif"],
                thrust_in,
                belok_in,
                pompa_in,
                hover_in,
                sample_in,
                FORTRAN_STEP_DT,
            )
            if st is None:
                print(f"[ENGINE] Peringatan step Fortran gagal: {bridge.last_error}")
                break
            terapkan_state_fortran(st, snap=False)

        alpha_vis = min(1.0, 14.0 * dt)
        game_state["pos"] = lerp(game_state["pos"], game_state["target_render_pos"], alpha_vis)
        yaw_diff = (game_state["target_render_yaw"] - game_state["yaw"] + 540.0) % 360.0 - 180.0
        game_state["yaw"] = (game_state["yaw"] + yaw_diff * alpha_vis) % 360.0
        game_state["yaw_rate"] = 0.0 if game_state["auto_stop"] else belok_in * 45.0

    # =====================================================================
    # CABANG 2: PYTHON FALLBACK
    # =====================================================================
    else:
        game_state["waktu"] += dt
        game_state["oksigen"] = max(0.0, 100.0 * (1.0 - game_state["waktu"] / game_state["max_waktu"]))

        if held_keys['e']:
            game_state["massa_ballast"] = min(game_state["max_ballast"], game_state["massa_ballast"] + 160.0 * dt)
        if held_keys['c']:
            game_state["massa_ballast"] = max(0.0, game_state["massa_ballast"] - 160.0 * dt)

        depth = max(0.0, -game_state["pos"].y)
        game_state["depth"] = depth
        suhu, sal = interpolasi_linear(game_state["profil_data"], depth)
        o2_air = interpolasi_1d(OCEAN_PROFILES[game_state["profil_id"]]["oksigen_fallback"], depth)
        rho = hitung_densitas(suhu, sal)
        tekanan_bar = (P_ATM + rho * G * depth) / 100000.0
        game_state["suhu"] = suhu
        game_state["salinitas"] = sal
        game_state["oksigen_air"] = o2_air
        game_state["rho"] = rho
        game_state["tekanan_bar"] = tekanan_bar
        game_state["cepat_bunyi"] = hitung_bunyi_mackenzie(suhu, sal, depth)
        game_state["cahaya"] = math.exp(-0.045 * depth)

        if game_state["auto_stop"]:
            ideal_ballast = clamp(rho * game_state["vol_kapal"] - game_state["massa_kosong"], 0.0, game_state["max_ballast"])
            game_state["massa_ballast"] = lerp(game_state["massa_ballast"], ideal_ballast, min(1.0, 6.0 * dt))

        fb = rho * G * game_state["vol_kapal"]
        w = (game_state["massa_kosong"] + game_state["massa_ballast"]) * G
        fnet_z = fb - w
        game_state["fb"] = fb
        game_state["w"] = w
        game_state["fnet_z"] = fnet_z

        vy = game_state["vel"].y
        if game_state["auto_stop"] and abs(vy) < 0.15:
            game_state["kondisi_vertikal"] = "HOVER (STOP)"
        elif vy > 0.15 or fnet_z > 120.0:
            game_state["kondisi_vertikal"] = "ASCENDING"
        elif vy < -0.15 or fnet_z < -120.0:
            game_state["kondisi_vertikal"] = "DESCENDING"
        else:
            game_state["kondisi_vertikal"] = "NEUTRAL"

        target_yaw_rate = 0.0 if game_state["auto_stop"] else belok_in * 55.0
        game_state["yaw_rate"] = lerp(game_state["yaw_rate"], target_yaw_rate, min(1.0, 7.5 * dt))
        game_state["yaw"] = (game_state["yaw"] + game_state["yaw_rate"] * dt) % 360.0

        rad = math.radians(game_state["yaw"])
        fwd_vec = Vec3(math.sin(rad), 0, math.cos(rad))

        thrust_force = Vec3(0, 0, 0)
        if not game_state["auto_stop"]:
            if held_keys['w']:
                thrust_force += fwd_vec * 24000.0
            if held_keys['s']:
                thrust_force -= fwd_vec * 18000.0

        total_mass = game_state["massa_kosong"] + game_state["massa_ballast"]
        if game_state["auto_stop"]:
            arus_force = Vec3(0, 0, 0)
            horiz_drag_coeff = 18000.0
            vert_drag_coeff = 18000.0
        else:
            arus_force = Vec3(game_state["arus_x"] * 220.0, 0, game_state["arus_z"] * 220.0)
            horiz_drag_coeff = 2600.0 if (held_keys['w'] or held_keys['s']) else 6200.0
            vert_drag_coeff = 4200.0

        acc_x = (thrust_force.x + arus_force.x - game_state["vel"].x * horiz_drag_coeff) / total_mass
        acc_z = (thrust_force.z + arus_force.z - game_state["vel"].z * horiz_drag_coeff) / total_mass
        acc_y = (fnet_z - game_state["vel"].y * vert_drag_coeff) / total_mass

        game_state["vel"].x += acc_x * dt
        game_state["vel"].z += acc_z * dt
        game_state["vel"].y += acc_y * dt

        if game_state["auto_stop"]:
            if abs(game_state["vel"].x) < 0.08:
                game_state["vel"].x = 0.0
            if abs(game_state["vel"].z) < 0.08:
                game_state["vel"].z = 0.0
            if abs(game_state["vel"].y) < 0.08:
                game_state["vel"].y = 0.0

        game_state["pos"] += game_state["vel"] * dt
        game_state["pos"].x = clamp(game_state["pos"].x, -BATAS_PETA, BATAS_PETA)
        game_state["pos"].z = clamp(game_state["pos"].z, -BATAS_PETA, BATAS_PETA)

        dasar_y = tinggi_dasar_mesh(game_state["pos"].x, game_state["pos"].z)
        game_state["dasar_laut"] = abs(dasar_y)
        min_y = dasar_y + 2.4
        if game_state["pos"].y > 0.0:
            game_state["pos"].y = 0.0
            if game_state["vel"].y > 0:
                game_state["vel"].y = 0.0
        elif game_state["pos"].y < min_y:
            game_state["pos"].y = min_y
            if game_state["vel"].y < -3.0:
                game_state["hull"] = max(0.0, game_state["hull"] - 2.0)
            if game_state["vel"].y < 0:
                game_state["vel"].y = 0.0

    # =====================================================================
    # UPDATE VISUAL KAPAL, PARTIKEL, & KAMERA
    # =====================================================================
    rad = math.radians(game_state["yaw"])
    forward_vec = Vec3(math.sin(rad), 0, math.cos(rad))
    depth = max(0.0, -game_state["pos"].y)
    game_state["depth"] = depth

    target_pitch = clamp(-game_state["vel"].y * PITCH_GAIN, -PITCH_MAX, PITCH_MAX)
    target_roll = clamp(-(game_state["yaw_rate"] / 55.0) * ROLL_GAIN, -ROLL_MAX, ROLL_MAX)
    game_state["pitch"] = lerp(game_state["pitch"], target_pitch, min(1.0, 6.0 * dt))
    game_state["roll"] = lerp(game_state["roll"], target_roll, min(1.0, 6.0 * dt))

    sub_root.position = game_state["pos"]
    sub_root.rotation = Vec3(game_state["pitch"], game_state["yaw"], game_state["roll"])

    spin_speed = 60.0 if game_state["auto_stop"] else (220.0 + abs(throttle_power) * 1150.0)
    prop_l.rotation_z += spin_speed * dt
    prop_r.rotation_z -= spin_speed * dt
    sub_fin_l.rotation_x = game_state["pitch"] * 1.2
    sub_fin_r.rotation_x = game_state["pitch"] * 1.2
    sub_strobe.visible = (int(anim_t * 3) % 2 == 0)

    speed_mag = game_state["vel"].length()
    if speed_mag > 0.5 and random.random() < 0.55:
        wb_item = wake_bubbles[wake_idx]
        wake_idx = (wake_idx + 1) % len(wake_bubbles)
        rear_pos = game_state["pos"] - forward_vec * 3.4 + Vec3(random.uniform(-1.5, 1.5), -0.3, random.uniform(-1.5, 1.5))
        wb_item["ent"].position = rear_pos
        wb_item["life"] = 1.6
        wb_item["vel"] = Vec3(random.uniform(-0.3, 0.3), random.uniform(0.6, 1.4), random.uniform(-0.3, 0.3))

    for wb_item in wake_bubbles:
        if wb_item["life"] > 0.0:
            wb_item["life"] -= dt
            wb_item["ent"].position += wb_item["vel"] * dt
            if wb_item["life"] <= 0.0:
                wb_item["ent"].y = -500.0

    _update_kamera_dan_lingkungan(dt, forward_vec, depth)

    target_ring_outer.rotation_y += 45.0 * dt
    target_ring_inner.rotation_y -= 75.0 * dt
    for p in particles:
        if distance(p.position, game_state["pos"]) > 75.0:
            p.position = game_state["pos"] + Vec3(random.uniform(-60, 60), random.uniform(-40, 40), random.uniform(-60, 60))

    # =====================================================================
    # UPDATE HUD TELEMETRI, STATUS ZONA, & LENGAN ROBOTIK
    # =====================================================================
    to_target = game_state["target_pos"] - game_state["pos"]
    dist_3d = to_target.length()
    angle_to_target = math.degrees(math.atan2(to_target.x, to_target.z))
    rel_angle = (angle_to_target - game_state["yaw"] + 540.0) % 360.0 - 180.0
    if abs(rel_angle) < 12.0:
        arah_str = "LURUS"
    elif rel_angle > 0:
        arah_str = f"KANAN {abs(rel_angle):.0f} deg"
    else:
        arah_str = f"KIRI {abs(rel_angle):.0f} deg"

    dz_target = game_state["target_depth"] - depth
    if dz_target > 4.0:
        vert_str = f"TURUN {abs(dz_target):.1f}m [E]"
    elif dz_target < -4.0:
        vert_str = f"NAIK {abs(dz_target):.1f}m [C]"
    else:
        vert_str = "KEDALAMAN PAS"

    stop_hud_btn.color = color.orange if game_state["auto_stop"] else color.red
    stop_hud_btn.text = "HOVER AKTIF (DIAM)" if game_state["auto_stop"] else "REM & HOVER [SPASI]"

    eng_tag = "F90" if game_state["use_fortran"] else "PY"
    hud_nav_text.text = (
        f"[{eng_tag}] TARGET: {dist_3d:.1f}m | {arah_str} | {vert_str} | "
        f"{'HOVER' if game_state['auto_stop'] else 'GERAK'}"
    )

    if game_state["use_fortran"]:
        mp = game_state["misi_pilihan_aktif"]
        target_total = 1 if mp > 0 else 4
        k = game_state["misi_aktif"]
        tag_misi = f"MISI PILIHAN {k}" if mp > 0 else f"MISI {k}/4"

        if game_state["tekanan_bar"] > game_state["max_bar"]:
            hud_alert_text.text = f"BAHAYA: TEKANAN > {game_state['max_bar']:.0f} BAR! SEGERA NAIK DENGAN [C]!"
            hud_alert_text.color = color.red
        elif game_state["exe_lama_warning"] and game_state["waktu"] < 8.0:
            hud_alert_text.text = "PERINGATAN: .exe Fortran versi lama! Rebuild PDOKBRAINGAME.f90 untuk fitur pilih misi."
            hud_alert_text.color = color.orange
        else:
            info = game_state["info_sample"]
            batas_laju = 0.6 if k == 4 else 1.5
            if k >= 1 and info == 2:
                hud_alert_text.text = f"ZONA {tag_misi}: Laju {speed_mag:.2f} > {batas_laju:.1f} m/s. Tekan [SPASI]!"
                hud_alert_text.color = color.yellow
            elif k >= 1 and info == 3:
                hud_alert_text.text = f"SAMPLING {tag_misi}... Tahan [F] ({game_state['arm_progress']:.0f}%)"
                hud_alert_text.color = color.lime
            elif k >= 1 and info == 4:
                hud_alert_text.text = f"SIAP SAMPLING {tag_misi}! Tahan [F] ({game_state['arm_progress']:.0f}%)"
                hud_alert_text.color = color.lime
            elif held_keys['f']:
                hud_alert_text.text = "TES LENGAN CTD [F]: aktif (masuk ke suar hijau untuk mengambil data)"
                hud_alert_text.color = color.yellow
            else:
                hud_alert_text.text = f"{game_state['misi_label']} | Selesai: {game_state['misi_selesai']}/{target_total}"
                hud_alert_text.color = color.yellow

        hud_status_text.text = (
            f"Wilayah : {game_state['nama_profil']}\n"
            f"CTD     : T={game_state['suhu']:.2f}C | S={game_state['salinitas']:.2f} PSU\n"
            f"Rho / c : {game_state['rho']:.2f} kg/m3 | {game_state['cepat_bunyi']:.1f} m/s\n"
            f"Tekanan : {game_state['tekanan_bar']:.2f}/{game_state['max_bar']:.1f} Bar (Dasar {game_state['dasar_laut']:.0f}m)\n"
            f"Status  : H:{game_state['hull']:.0f}% U:{game_state['oksigen']:.0f}% "
            f"B:{game_state['baterai']:.0f}% T:{game_state['termal']:.0f}%"
        )
    else:
        game_state["py_zone_state"] = "OUT"
        if game_state["tekanan_bar"] > game_state["max_bar"]:
            game_state["hull"] = max(0.0, game_state["hull"] - (game_state["tekanan_bar"] - game_state["max_bar"]) * 6.5 * dt)
            hud_alert_text.text = f"BAHAYA KRITIS: TEKANAN > {game_state['max_bar']:.0f} BAR! SEGERA NAIK [C]!"
            hud_alert_text.color = color.red
        elif dist_3d <= RADIUS_ZONA_PYTHON:
            if abs(dz_target) > TOLERANSI_LAPISAN:
                game_state["py_zone_state"] = "SPEED_WAIT"
                hud_alert_text.text = (
                    f"ZONA TARGET: selisih kedalaman {abs(dz_target):.1f}m (maks +/-{TOLERANSI_LAPISAN:.0f}m)"
                )
                hud_alert_text.color = color.yellow
            elif abs(game_state["vel"].y) <= 0.65:
                if held_keys['f']:
                    game_state["py_zone_state"] = "SAMPLING"
                    game_state["arm_progress"] = min(100.0, game_state["arm_progress"] + 28.0 * dt)
                    hud_alert_text.text = f"SAMPLING CTD... Tahan [F] ({game_state['arm_progress']:.0f}%)"
                else:
                    game_state["py_zone_state"] = "READY"
                    hud_alert_text.text = f"ZONA TARGET! Tahan [F] untuk sampel CTD ({game_state['arm_progress']:.0f}%)"
                hud_alert_text.color = color.lime
            else:
                game_state["py_zone_state"] = "SPEED_WAIT"
                hud_alert_text.text = "ZONA TARGET: Tekan [SPASI] untuk hover lalu tahan [F]!"
                hud_alert_text.color = color.yellow
        elif held_keys['f']:
            hud_alert_text.text = "TES LENGAN CTD [F]: aktif (masuk ke suar hijau untuk mengambil data)"
            hud_alert_text.color = color.yellow
        else:
            hud_alert_text.text = f"MISI: {game_state['misi_label']} | O2: {game_state['oksigen']:.0f}%"
            hud_alert_text.color = color.yellow

        hud_status_text.text = (
            f"Wilayah : {game_state['nama_profil']}\n"
            f"CTD     : T={game_state['suhu']:.2f}C | S={game_state['salinitas']:.2f} PSU\n"
            f"Densitas: {game_state['rho']:.2f} kg/m3 (sig-t: {game_state['rho']-1000:.2f})\n"
            f"Tekanan : {game_state['tekanan_bar']:.2f}/{game_state['max_bar']:.1f} Bar (Dasar {game_state['dasar_laut']:.0f}m)\n"
            f"Hull/O2 : Hull {game_state['hull']:.1f}% | Oksigen {game_state['oksigen']:.1f}%"
        )

    # Jalankan animasi lengan robotik ROV sesuai status zona & tombol F
    update_lengan_robot(dt, rel_angle, dz_target)

    hud_ctrl_text.text = (
        f"Posisi  : X={game_state['pos'].x:.1f} | Y={game_state['pos'].z:.1f} | D={depth:.1f}m\n"
        f"Gerak   : {game_state['kondisi_vertikal']} (Vy:{game_state['vel'].y:+.2f} | {speed_mag:.1f} m/s)\n"
        f"Gaya(N) : Fb={game_state['fb']:.0f} | W={game_state['w']:.0f} | Net={game_state['fnet_z']:+.0f}\n"
        f"Ballast : {game_state['massa_ballast']:.0f}/{game_state['max_ballast']:.0f} kg [E/C]\n"
        f"Sampel  : {game_state['arm_progress']:.0f}% Terambil [F]"
    )

    # =====================================================================
    # CEK KONDISI AKHIR (EFEK FORTRAN / KONDISI PYTHON)
    # =====================================================================
    if game_state["use_fortran"]:
        efek = game_state["efek_kode"]
        if efek == 5:
            mulai_animasi_selesai()
        elif efek == 1:
            mulai_ledakan("HULL IMPLOSION: Lambung hancur akibat tekanan hidrostatik ekstrem.")
        elif efek == 2:
            mulai_ledakan("BLACKOUT: Cadangan udara kapal selam telah habis.")
        elif efek == 3:
            sub_light.color = c255(10, 12, 18)
            beam_l.visible = False
            beam_r.visible = False
            ambient_light.color = c255(12, 18, 28)
            selesai_misi(sukses=False, alasan="POWERDOWN: Daya baterai kapal habis di laut dalam.")
        elif efek == 4:
            selesai_misi(sukses=False, alasan="THERMAL FAILURE: Stabilitas termal gagal akibat suhu ekstrem.")
    else:
        if game_state["arm_progress"] >= 100.0:
            mulai_animasi_selesai()
        elif game_state["hull"] <= 0.0:
            mulai_ledakan("HULL IMPLOSION: Lambung hancur akibat tekanan hidrostatik ekstrem.")
        elif game_state["oksigen"] <= 0.0:
            mulai_ledakan("OXYGEN DEPLETED: Cadangan oksigen & daya baterai habis.")

def selesai_misi(sukses, alasan=""):
    mouse.locked = False
    game_state["mode"] = "END"
    hud_group.enabled = False
    end_panel.enabled = True

    mp = game_state["misi_pilihan_aktif"]
    target_total = 1 if (game_state["use_fortran"] and mp > 0) else 4

    if sukses:
        poin_waktu = 400.0 * max(0.0, 1.0 - game_state["waktu"] / game_state["max_waktu"])
        poin_hull = 400.0 * (game_state["hull"] / 100.0)
        poin_safety = 200.0 * max(0.0, 1.0 - (game_state["tekanan_bar"] / game_state["max_bar"]) * 0.4)
        skor = max(200.0, min(1000.0, poin_waktu + poin_hull + poin_safety))
        game_state["status_akhir"] = "SUKSES (MISSION ACCOMPLISHED)"
        game_state["alasan_gagal"] = ""
        game_state["skor"] = skor
        if game_state["use_fortran"]:
            end_title.text = (
                f"MISI {mp} ({MISI_SHORT_FORTRAN[mp].upper()}) SELESAI!"
                if mp > 0 else "SEMUA 4 MISI SELESAI!"
            )
        else:
            end_title.text = "MISI BERHASIL! SAMPEL CTD 3D DIAMANKAN"
        end_title.color = color.lime
    else:
        game_state["status_akhir"] = "GAGAL (MISSION FAILED)"
        game_state["alasan_gagal"] = alasan
        game_state["skor"] = 0.0
        end_title.text = "MISI GAGAL!"
        end_title.color = color.red

    simpan_laporan_misi(game_state)

    sebab_line = f"Penyebab           : {alasan}\n" if alasan else ""
    extra_misi = ""
    if game_state["use_fortran"]:
        extra_misi = (
            f"Mode Misi          : {MISI_NAMES_FORTRAN[mp]}\n"
            f"Misi Selesai       : {game_state['misi_selesai']} / {target_total} misi Fortran\n"
        )

    end_summary.text = (
        f"Engine Fisika      : {'FORTRAN (' + game_state['fortran_exe_name'] + ')' if game_state['use_fortran'] else 'PYTHON FALLBACK'}\n"
        f"Wilayah Perairan   : {game_state['nama_profil']}\n"
        f"Sumber Data CTD    : {game_state['sumber_data']}\n"
        f"Status Misi        : {game_state['status_akhir']}\n"
        f"{sebab_line}"
        f"{extra_misi}"
        f"Kedalaman Akhir    : {game_state['depth']:.1f} m\n"
        f"T / S Akhir        : {game_state['suhu']:.2f} degC / {game_state['salinitas']:.2f} PSU\n"
        f"Tekanan Akhir      : {game_state['tekanan_bar']:.2f} / {game_state['max_bar']:.1f} Bar\n"
        f"Integritas Lambung : {game_state['hull']:.1f} %\n"
        f"Total Waktu Misi   : {game_state['waktu']:.1f} detik\n"
        f"Skor Akhir Pilot   : {game_state['skor']:.2f} / 1000.00 poin\n\n"
        f">> Laporan visual: mission_report_3d.txt | Laporan Fortran: laporan_misi.txt"
    )

app.run()
