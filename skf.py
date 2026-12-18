
import sys
import re
import sqlite3
import unicodedata
import os

import fitz
from rapidfuzz import fuzz
import pandas as pd


# ============================================================
# LANOX SKD INTELLIGENCE SYSTEM
# ============================================================

PDF_PATH = "kemenag.pdf"
DB_PATH = "skd.db"

# ============================================================
# WARNA TERMINAL
# ============================================================

class C:
    RESET = "\033[0m"
    BOLD = "\033[1m"
    RED = "\033[91m"
    GREEN = "\033[92m"
    YELLOW = "\033[93m"
    BLUE = "\033[94m"
    MAGENTA = "\033[95m"
    CYAN = "\033[96m"
    WHITE = "\033[97m"
    GRAY = "\033[90m"


def clear():
    os.system("clear")


def info(teks):
    print(f"{C.CYAN}[INFO]{C.RESET} {teks}")


def sukses(teks):
    print(f"{C.GREEN}[OK]{C.RESET} {teks}")


def warning(teks):
    print(f"{C.YELLOW}[!]{C.RESET} {teks}")


def error(teks):
    print(f"{C.RED}[ERROR]{C.RESET} {teks}")


# ============================================================
# NORMALISASI PENDIDIKAN
# ============================================================

ALIAS = {
    "pai": "pendidikan agama islam",
    "pend agama islam": "pendidikan agama islam",
    "s1": "s1",
    "s-1": "s1",
    "s.1": "s1",
    "sarjana": "s1",
}


def norm(s: str) -> str:
    if not s:
        return ""

    s = unicodedata.normalize(
        "NFKD", str(s)
    ).encode("ascii", "ignore").decode()

    s = s.lower()

    s = re.sub(r"\bs[\-\.\s]?1\b", "s1", s)
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()

    for k, v in ALIAS.items():
        if k in s:
            s = s.replace(k, v)

    return s


# ============================================================
# BANNER
# ============================================================

BANNER = r"""
██╗      █████╗ ███╗   ██╗ ██████╗ ██╗  ██╗
██║     ██╔══██╗████╗  ██║██╔═══██╗╚██╗██╔╝
██║     ███████║██╔██╗ ██║██║   ██║ ╚███╔╝
██║     ██╔══██║██║╚██╗██║██║   ██║ ██╔██╗
███████╗██║  ██║██║ ╚████║╚██████╔╝██╔╝ ██╗
╚══════╝╚═╝  ╚═╝╚═╝  ╚═══╝ ╚═════╝ ╚═╝  ╚═╝
"""


def tampilkan_banner():
    print(C.CYAN + C.BOLD + BANNER + C.RESET)

    print(
        f"{C.YELLOW}          SKD INTELLIGENCE SYSTEM{C.RESET}"
    )

    print(
        f"{C.WHITE}       Seleksi Kompetensi Dasar CPNS{C.RESET}"
    )

    print(C.GRAY + "━" * 60 + C.RESET)

    print(
        f"{C.GREEN}       DATABASE PESERTA | ANALISIS | RANKING{C.RESET}"
    )

    print(C.GRAY + "━" * 60 + C.RESET)


# ============================================================
# PARSE HEADER PDF
# ============================================================

def parse_header(text, state):

    lines = [
        ln.strip()
        for ln in text.splitlines()
        if ln.strip()
    ]

    def ambil(label):

        for i, ln in enumerate(lines):

            if re.search(
                rf"^{label}\s*:",
                ln,
                re.I
            ):

                val = re.sub(
                    rf"^{label}\s*:\s*",
                    "",
                    ln,
                    flags=re.I
                ).strip()

                val = re.sub(
                    r"^\d+\s*[-–]?\s*",
                    "",
                    val
                ).strip()

                j = i + 1

                while (
                    not val
                    and j < len(lines)
                    and not re.match(
                        r"^(Jabatan|Lokasi|Jenis|Pendidikan|Halaman)\s*:",
                        lines[j],
                        re.I
                    )
                ):

                    val = lines[j]
                    j += 1

                return val

        return None

    inst = ambil("Instansi")
    jab = ambil("Jabatan Formasi")
    lok = ambil("Lokasi Formasi")

    for i, ln in enumerate(lines):

        if re.search(
            r"^Lokasi Formasi\s*:",
            ln,
            re.I
        ):

            nxt = (
                lines[i + 1]
                if i + 1 < len(lines)
                else ""
            )

            if nxt and not re.match(
                r"^(Jenis|Pendidikan|Halaman|No\b)",
                nxt,
                re.I
            ):

                lok = f"{lok} {nxt}".strip()

    if inst:
        state["instansi"] = inst

    if jab:
        state["jabatan"] = jab

    if lok:
        state["lokasi"] = lok


# ============================================================
# PEMBERSIHAN DATA
# ============================================================

def bersih(x):

    return (
        re.sub(r"\s+", " ", str(x)).strip()
        if x is not None
        else ""
    )


# ============================================================
# EKSTRAKSI TABEL PDF
# ============================================================

def ekstrak_baris(page):

    hasil = []

    try:
        tables = page.find_tables()
    except Exception:
        tables = []

    for t in tables:

        rows = t.extract()
        prev = None

        for r in rows:

            if not r:
                continue

            r = [bersih(c) for c in r]

            if len(r) >= 4 and (
                r[0].lower() == "no"
                or "no peserta" in " ".join(r[:3]).lower()
            ):
                continue

            ada_nopes = any(
                re.fullmatch(r"\d{15,20}", c)
                for c in r
            )

            if ada_nopes:

                idx = next(
                    i for i, c in enumerate(r)
                    if re.fullmatch(r"\d{15,20}", c)
                )

                no_peserta = r[idx]

                no = (
                    r[idx - 1]
                    if idx - 1 >= 0
                    else ""
                )

                nama = (
                    r[idx + 1]
                    if idx + 1 < len(r)
                    else ""
                )

                pend = (
                    r[idx + 2]
                    if idx + 2 < len(r)
                    else ""
                )

                tahun = (
                    r[idx + 3]
                    if idx + 3 < len(r)
                    else ""
                )

                twk = (
                    r[idx + 4]
                    if idx + 4 < len(r)
                    else ""
                )

                tiu = (
                    r[idx + 5]
                    if idx + 5 < len(r)
                    else ""
                )

                tkp = (
                    r[idx + 6]
                    if idx + 6 < len(r)
                    else ""
                )

                total = (
                    r[idx + 7]
                    if idx + 7 < len(r)
                    else ""
                )

                ket = (
                    r[idx + 8]
                    if idx + 8 < len(r)
                    else ""
                )

                row = dict(
                    no=no,
                    no_peserta=no_peserta,
                    nama=nama,
                    pendidikan=pend,
                    tahun=tahun,
                    twk=twk,
                    tiu=tiu,
                    tkp=tkp,
                    total=total,
                    ket=ket
                )

                hasil.append(row)
                prev = row

            elif prev is not None and any(r):

                tambahan = " ".join(
                    c for c in r if c
                )

                if tambahan and not re.fullmatch(
                    r"[\d\s]+",
                    tambahan
                ):

                    prev["pendidikan"] = (
                        prev["pendidikan"]
                        + " "
                        + tambahan
                    ).strip()

    return hasil


# ============================================================
# BUILD DATABASE
# ============================================================

def build_db():

    if not os.path.exists(PDF_PATH):
        error(f"File PDF tidak ditemukan: {PDF_PATH}")
        return

    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS peserta (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            instansi TEXT,
            lokasi TEXT,
            jabatan TEXT,
            no INTEGER,
            no_peserta TEXT,
            nama TEXT,
            pendidikan TEXT,
            tahun TEXT,
            twk TEXT,
            tiu TEXT,
            tkp TEXT,
            total TEXT,
            ket TEXT,
            daerah_norm TEXT,
            pend_norm TEXT
        )
    """)

    cur.execute("DELETE FROM peserta")

    cur.execute("""
        CREATE INDEX IF NOT EXISTS idx_daerah
        ON peserta(daerah_norm)
    """)

    cur.execute("""
        CREATE INDEX IF NOT EXISTS idx_pend
        ON peserta(pend_norm)
    """)

    try:

        doc = fitz.open(PDF_PATH)

        total_hal = len(doc)

        print(
            f"\n{C.CYAN}Total halaman PDF: {total_hal}{C.RESET}"
        )

        state = {
            "instansi": "",
            "lokasi": "",
            "jabatan": ""
        }

        batch = []

        for i, page in enumerate(doc):

            text = page.get_text("text")

            parse_header(text, state)

            for b in ekstrak_baris(page):

                daerah_gabung = (
                    f"{state['instansi']} "
                    f"{state['lokasi']} "
                    f"{state['jabatan']}"
                )

                batch.append((
                    state["instansi"],
                    state["lokasi"],
                    state["jabatan"],
                    b["no"],
                    b["no_peserta"],
                    b["nama"],
                    b["pendidikan"],
                    b["tahun"],
                    b["twk"],
                    b["tiu"],
                    b["tkp"],
                    b["total"],
                    b["ket"],
                    norm(daerah_gabung),
                    norm(b["pendidikan"])
                ))

            if len(batch) >= 1000:

                cur.executemany("""
                    INSERT INTO peserta (
                        instansi, lokasi, jabatan, no,
                        no_peserta, nama, pendidikan,
                        tahun, twk, tiu, tkp, total,
                        ket, daerah_norm, pend_norm
                    )
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """, batch)

                con.commit()
                batch.clear()

            if i % 20 == 0 or i == total_hal - 1:

                persen = (
                    (i + 1) / total_hal * 100
                )

                print(
                    f"\r{C.GREEN}Memproses PDF: "
                    f"{i+1}/{total_hal} "
                    f"({persen:.1f}%){C.RESET}",
                    end="",
                    flush=True
                )

        if batch:

            cur.executemany("""
                INSERT INTO peserta (
                    instansi, lokasi, jabatan, no,
                    no_peserta, nama, pendidikan,
                    tahun, twk, tiu, tkp, total,
                    ket, daerah_norm, pend_norm
                )
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, batch)

            con.commit()

        cur.execute(
            "SELECT COUNT(*) FROM peserta"
        )

        jumlah = cur.fetchone()[0]

        print()

        sukses(
            f"Database selesai! Total peserta: {jumlah}"
        )

        doc.close()

    except Exception as e:

        con.rollback()
        error(f"Gagal membangun database: {e}")

    finally:

        con.close()


# ============================================================
# PENCARIAN PESERTA
# ============================================================

def cari(daerah, pendidikan, threshold=80):

    con = sqlite3.connect(DB_PATH)

    try:

        df = pd.read_sql_query("""
            SELECT instansi, lokasi, jabatan, no,
            no_peserta, nama, pendidikan, tahun,
            twk, tiu, tkp, total, ket,
            daerah_norm, pend_norm
            FROM peserta
        """, con)

    finally:

        con.close()

    d_norm = norm(daerah)
    p_norm = norm(pendidikan)

    if not d_norm or not p_norm:
        warning("Daerah dan pendidikan wajib diisi.")
        return pd.DataFrame()

    df["daerah_norm"] = (
        df["daerah_norm"]
        .fillna("")
        .astype(str)
    )

    df["pend_norm"] = (
        df["pend_norm"]
        .fillna("")
        .astype(str)
    )

    # FILTER DAERAH
    mask_d = pd.Series(
        [
            bool(
                d_norm in x
                or fuzz.partial_ratio(d_norm, x) >= threshold
            )
            for x in df["daerah_norm"]
        ],
        index=df.index,
        dtype=bool
    )

    # FILTER PENDIDIKAN
    mask_p = pd.Series(
        [
            bool(
                p_norm in x
                or fuzz.token_set_ratio(p_norm, x) >= threshold
                or fuzz.partial_ratio(p_norm, x) >= threshold
            )
            for x in df["pend_norm"]
        ],
        index=df.index,
        dtype=bool
    )

    res = df.loc[mask_d & mask_p].copy()

    res["Total_num"] = pd.to_numeric(
        res["total"],
        errors="coerce"
    )

    res = res.sort_values(
        "Total_num",
        ascending=False
    )

    res = res.rename(columns={
        "instansi": "Instansi",
        "lokasi": "Lokasi",
        "jabatan": "Jabatan",
        "nama": "Nama",
        "pendidikan": "Pendidikan",
        "twk": "TWK",
        "tiu": "TIU",
        "tkp": "TKP",
        "total": "Total",
        "ket": "Keterangan",
        "no_peserta": "NoPeserta"
    })

    return res


# ============================================================
# TAMPILKAN TABEL
# ============================================================

def tampilkan_tabel(df, max_rows=50):

    if df.empty:

        error("Tidak ada peserta yang cocok.")
        return

    kolom = [
        "Nama",
        "Pendidikan",
        "TWK",
        "TIU",
        "TKP",
        "Total",
        "Keterangan",
        "Instansi",
        "Lokasi"
    ]

    print(
        f"\n{C.CYAN}{C.BOLD}HASIL PENCARIAN PESERTA{C.RESET}"
    )

    print(C.GRAY + "━" * 60 + C.RESET)

    print(
        df[kolom]
        .head(max_rows)
        .to_string(index=False)
    )

    print(
        f"\n{C.GREEN}Total ditemukan: {len(df)} peserta{C.RESET}"
    )

    if len(df) > max_rows:

        warning(
            f"Menampilkan {max_rows} dari {len(df)} peserta."
        )


# ============================================================
# ANALISIS PELUANG
# ============================================================

def analisis_peluang(
    df,
    twk,
    tiu,
    tkp,
    pg_twk=65,
    pg_tiu=80,
    pg_tkp=166,
    pg_total=None,
    kuota=None
):

    if pg_total is None:
        pg_total = pg_twk + pg_tiu + pg_tkp

    total_kamu = twk + tiu + tkp

    def status(skor, pg):

        return (
            "LULUS"
            if skor >= pg
            else "TIDAK LULUS"
        )

    def selisih(skor, pg):

        d = skor - pg

        return f"+{d}" if d >= 0 else str(d)

    print("\n" + C.CYAN + "=" * 72 + C.RESET)

    print(
        f"{C.BOLD}{C.YELLOW}ANALISIS PELUANG PASSING GRADE SKD{C.RESET}"
    )

    print(C.CYAN + "=" * 72 + C.RESET)

    print(
        f"Skor kamu : TWK={twk}, TIU={tiu}, "
        f"TKP={tkp}, Total={total_kamu}"
    )

    print(
        f"Passing grade : TWK={pg_twk}, TIU={pg_tiu}, "
        f"TKP={pg_tkp}, Total={pg_total}\n"
    )

    print(C.BOLD + "CEK KOMPONEN:" + C.RESET)

    komponen = [
        ("TWK", twk, pg_twk),
        ("TIU", tiu, pg_tiu),
        ("TKP", tkp, pg_tkp),
        ("Total", total_kamu, pg_total)
    ]

    for nama, skor, pg in komponen:

        warna = (
            C.GREEN
            if skor >= pg
            else C.RED
        )

        print(
            f"{nama:<8}: {skor:>4} vs {pg:>4} "
            f"-> {warna}{status(skor, pg)}{C.RESET} "
            f"(selisih {selisih(skor, pg)})"
        )

    semua_lolos = all(
        skor >= pg
        for _, skor, pg in komponen
    )

    print(
        f"\nStatus passing grade: "
        f"{C.GREEN if semua_lolos else C.RED}"
        f"{'MEMENUHI' if semua_lolos else 'TIDAK MEMENUHI'}"
        f"{C.RESET}"
    )

    data = df.copy()

    for c in ["TWK", "TIU", "TKP", "Total"]:

        data[c] = pd.to_numeric(
            data[c],
            errors="coerce"
        )

    valid = data.dropna(
        subset=["Total", "TWK", "TIU", "TKP"]
    )

    N = len(valid)

    if N == 0:

        warning(
            "Data peserta tidak cukup untuk analisis distribusi."
        )

        return

    lolos_mask = (
        (valid["TWK"] >= pg_twk)
        & (valid["TIU"] >= pg_tiu)
        & (valid["TKP"] >= pg_tkp)
        & (valid["Total"] >= pg_total)
    )

    n_lolos = int(lolos_mask.sum())

    lebih_tinggi = int(
        (valid["Total"] > total_kamu).sum()
    )

    sama = int(
        (valid["Total"] == total_kamu).sum()
    )

    kurang = int(
        (valid["Total"] < total_kamu).sum()
    )

    ranking = lebih_tinggi + 1

    persentil = (
        (kurang + sama / 2) / N * 100
    )

    persen_di_bawah = (
        kurang / N * 100
    )

    med = valid["Total"].median()
    q1 = valid["Total"].quantile(0.25)
    q3 = valid["Total"].quantile(0.75)

    print("\n" + C.CYAN + "-" * 72 + C.RESET)

    print(
        C.BOLD + "PERBANDINGAN DATA PESERTA" + C.RESET
    )

    print(C.CYAN + "-" * 72 + C.RESET)

    print(f"Jumlah peserta: {N}")

    print(
        f"Memenuhi passing grade: "
        f"{n_lolos} ({n_lolos/N*100:.1f}%)"
    )

    print(
        f"Distribusi total: min={valid['Total'].min():.0f}, "
        f"Q1={q1:.0f}, median={med:.0f}, "
        f"Q3={q3:.0f}, max={valid['Total'].max():.0f}"
    )

    print(
        f"Total lebih tinggi dari kamu: {lebih_tinggi}"
    )

    print(f"Total sama: {sama}")
    print(f"Total lebih rendah: {kurang}")

    print(
        f"\n{C.YELLOW}Estimasi ranking: "
        f"{ranking} dari {N}{C.RESET}"
    )

    print(
        f"Persentil: {persentil:.1f}%"
    )

    print("\n" + C.CYAN + "-" * 72 + C.RESET)

    print(
        C.BOLD + "KESIMPULAN PELUANG" + C.RESET
    )

    print(C.CYAN + "-" * 72 + C.RESET)

    if semua_lolos:

        sukses(
            "Semua ambang passing grade terpenuhi."
        )

    else:

        gagal = []

        if twk < pg_twk:
            gagal.append(f"TWK kurang {pg_twk-twk}")

        if tiu < pg_tiu:
            gagal.append(f"TIU kurang {pg_tiu-tiu}")

        if tkp < pg_tkp:
            gagal.append(f"TKP kurang {pg_tkp-tkp}")

        if total_kamu < pg_total:
            gagal.append(f"Total kurang {pg_total-total_kamu}")

        error(
            "Belum memenuhi: " + ", ".join(gagal)
        )

    print(
        f"Persentase peserta dengan total lebih rendah: "
        f"{persen_di_bawah:.1f}%"
    )

    if kuota is not None:

        if ranking <= kuota:

            sukses(
                f"Ranking {ranking} berada dalam kuota {kuota}."
            )

        else:

            warning(
                f"Ranking {ranking} berada di luar kuota {kuota}."
            )

    else:

        info(
            "Kuota tidak diberikan; ranking hanya gambaran kompetisi."
        )

    warning(
        "Analisis ini bukan jaminan kelulusan seleksi resmi."
    )


# ============================================================
# MODE INTERAKTIF
# ============================================================

def mode_interaktif():

    clear()
    tampilkan_banner()

    if not os.path.exists(DB_PATH):

        warning("Database belum tersedia.")

        info("Membangun database dari PDF...")

        build_db()

        if not os.path.exists(DB_PATH):
            return

        print()

    daerah = input(
        f"{C.YELLOW}Daerah      : {C.RESET}"
    ).strip()

    pendidikan = input(
        f"{C.YELLOW}Pendidikan  : {C.RESET}"
    ).strip()

    if not daerah or not pendidikan:

        warning(
            "Daerah dan pendidikan wajib diisi."
        )

        return

    print(
        f"\n{C.CYAN}Memulai pencarian...{C.RESET}"
    )

    df = cari(
        daerah,
        pendidikan
    )

    print(
        f"\n{C.GREEN}Ditemukan {len(df)} peserta.{C.RESET}"
    )

    tampilkan_tabel(df)

    jawab = input(
        f"\n{C.YELLOW}Ingin analisis nilai SKD? (Y/N): {C.RESET}"
    ).strip().lower()

    if jawab in ("y", "ya", "yes"):

        try:

            twk = int(input("Skor tryout TWK : "))
            tiu = int(input("Skor tryout TIU : "))
            tkp = int(input("Skor tryout TKP : "))

            q = input(
                "Kuota formasi (Enter jika tidak tahu): "
            ).strip()

            kuota = int(q) if q else None

        except ValueError:

            warning("Input skor harus berupa angka.")
            return

        analisis_peluang(
            df,
            twk,
            tiu,
            tkp,
            kuota=kuota
        )

    else:

        info("Analisis nilai dilewati.")

    print("\n" + C.CYAN + "━" * 60 + C.RESET)

    sukses("LANOX SKD SYSTEM - SELESAI")


# ============================================================
# MAIN
# ============================================================

if __name__ == "__main__":

    try:

        if len(sys.argv) > 1 and sys.argv[1] == "build":

            build_db()
            sys.exit()

        if (
            len(sys.argv) >= 4
            and sys.argv[1] == "cari"
        ):

            daerah = sys.argv[2]
            pendidikan = sys.argv[3]

            rest = sys.argv[4:]

            if not os.path.exists(DB_PATH):

                warning(
                    "Database belum tersedia. Membangun dari PDF..."
                )

                build_db()

            print(
                f"\n{C.CYAN}PENCARIAN PESERTA{C.RESET}"
            )

            df = cari(
                daerah,
                pendidikan
            )

            print(
                f"\nDitemukan {len(df)} peserta."
            )

            tampilkan_tabel(df)

            if len(rest) >= 3:

                twk, tiu, tkp = map(
                    int,
                    rest[:3]
                )

                kuota = (
                    int(rest[3])
                    if len(rest) >= 4
                    else None
                )

                analisis_peluang(
                    df,
                    twk,
                    tiu,
                    tkp,
                    kuota=kuota
                )

            sys.exit()

        mode_interaktif()

    except KeyboardInterrupt:

        print(
            f"\n\n{C.YELLOW}Program dihentikan pengguna.{C.RESET}"
        )

    except Exception as e:

        error(f"Terjadi kesalahan: {e}")
        raise
